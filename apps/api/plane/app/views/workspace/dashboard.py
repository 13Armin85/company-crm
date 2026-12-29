"""Personal dashboards and scoped team monitoring."""

from datetime import datetime, timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from plane.app.services import daily_reports
from plane.app.services.access_control import has_permission
from plane.app.services.dashboard_layout import (
    add_tab,
    add_widget,
    default_layout,
    edit_report_cards,
    gallery,
    make_tab,
    personal_layout,
    reports_only_tab,
    reset_layout,
    save_layout,
    shared_tabs,
    starter_widgets,
    visible_report_tabs,
)
from plane.app.services.dashboard_team import settings_for, save_team_settings, subordinate_units, team_cards, team_scope, validate_rules, color_for
from plane.app.services.dashboard_widgets import widget_data
from plane.app.services.work_calendar import calendar_zone
from plane.app.services.entity_records import emit_definition, get_record, record_payload, save_record
from plane.app.services.unit_reports import UNIT_REPORTS_PERMISSION, report_people
from plane.app.services.table_page import paginate
from plane.db.models import (
    DashboardConfiguration, EntityType, EntityEvent, Issue, Notification,
    OrganizationRole, OrganizationUnitMember, WorkspaceMember,
)
from .entity import EngineAPIView


class DashboardEndpoint(EngineAPIView):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        can_unit_reports = has_permission(request.user, workspace, UNIT_REPORTS_PERMISSION, request=request)
        if not has_permission(request.user, workspace, "Dashboard.Personal.Manage", request=request):
            if can_unit_reports:
                layout, _ = personal_layout(workspace, request.user)
                return Response(
                    {
                        "tabs": [reports_only_tab(layout)],
                        "revision": layout.revision,
                        "gallery": [item for item in gallery(request, workspace) if item["type"] == "unit-reports"],
                        "can_unit_reports": True,
                        "can_manage_personal": False,
                    },
                    headers={"Cache-Control": "private, no-store"},
                )
            raise PermissionDenied()
        config, added = personal_layout(workspace, request.user)
        can_team = has_permission(request.user, workspace, "Dashboard.Team.View", request=request)
        tabs = visible_report_tabs(config.tabs, can_unit_reports)
        shared = shared_tabs(workspace, request.user)
        if not can_team:
            tabs = [{**tab, "widgets": [widget for widget in tab.get("widgets", []) if widget.get("type") != "team-cards"]} for tab in tabs]
            shared = [{**tab, "widgets": [widget for widget in tab.get("widgets", []) if widget.get("type") != "team-cards"]} for tab in shared]
        return Response({
            "tabs": tabs, "revision": config.revision,
            "default_updated": added, "shared_tabs": shared,
            "gallery": gallery(request, workspace),
            "can_share": has_permission(request.user, workspace, "Dashboard.Share", request=request),
            "can_team": can_team,
            "can_unit_reports": can_unit_reports,
            "can_manage_defaults": has_permission(request.user, workspace, "Dashboard.Default.Manage", request=request),
        }, headers={"Cache-Control": "private, no-store"})

    def put(self, request, slug):
        workspace = self.workspace(slug)
        if not has_permission(request.user, workspace, "Dashboard.Personal.Manage", request=request):
            row = edit_report_cards(
                workspace, request.user, request.data.get("tabs"), request.data.get("revision"), request
            )
            return Response({"tabs": [reports_only_tab(row)], "revision": row.revision})
        row = save_layout(workspace, request.user, request.data.get("tabs"), request.data.get("revision"), request=request)
        return Response({"tabs": row.tabs, "revision": row.revision})

    def delete(self, request, slug):
        workspace = self.workspace(slug)
        row = reset_layout(workspace, request.user, request.data.get("revision"), request=request)
        return Response({"tabs": row.tabs, "revision": row.revision})


class DashboardUnitReportsEndpoint(EngineAPIView):
    def get(self, request, slug, user_id=None):
        workspace = self.workspace(slug)
        self.require(request, workspace, UNIT_REPORTS_PERMISSION)
        day = daily_reports.parse_day(request.query_params.get("date"), workspace)
        people = WorkspaceMember.objects.filter(
            workspace=workspace,
            is_active=True,
            member__is_active=True,
            member__is_bot=False,
        ).exclude(member=request.user)
        allowed = report_people(request.user, workspace, request)
        if allowed is not None:
            people = people.filter(member_id__in=allowed)
        if user_id is not None:
            target = get_object_or_404(people.select_related("member"), member_id=user_id).member
            return Response(
                daily_reports.day_payload(workspace, request.user, target, day, request),
                headers={"Cache-Control": "private, no-store"},
            )
        rows = daily_reports.day_statuses(
            workspace, people.values_list("member_id", flat=True), day, day, include_items=False
        )
        summary = {status: 0 for status in daily_reports.DAY_STATUS_TITLES}
        for row in rows:
            if row["report"] and (row["report"].status == "draft" or not row["report"].has_items):
                row["status"] = "draft"
            summary[row["status"]] += 1

        def serialize(page):
            return [
                {
                    "person": daily_reports.person(row["user"]),
                    "status": row["status"],
                    "status_label": daily_reports.DAY_STATUS_TITLES[row["status"]],
                    "has_report": bool(row["report"] and row["report"].has_items),
                }
                for row in page
            ]

        response = paginate(
            request,
            rows,
            serialize,
            {"date": day.isoformat(), "date_text": daily_reports.fa_date(day), "summary": summary},
        )
        response["Cache-Control"] = "private, no-store"
        return response


class DashboardRoleEndpoint(EngineAPIView):
    def get(self, request, slug, role_id):
        workspace = self.workspace(slug)
        if not has_permission(request.user, workspace, "Dashboard.Default.Manage", request=request):
            raise PermissionDenied()
        role = get_object_or_404(OrganizationRole, workspace=workspace, id=role_id, is_active=True)
        row = DashboardConfiguration.objects.filter(workspace=workspace, role=role).first()
        starter = make_tab("پیش‌فرض نقش")
        starter["widgets"] = starter_widgets()
        can_unit_reports = has_permission(request.user, workspace, UNIT_REPORTS_PERMISSION, request=request)
        return Response({
            "role": str(role.id), "tabs": visible_report_tabs(row.tabs, can_unit_reports) if row else [starter],
            "revision": row.revision if row else 0,
            "gallery": gallery(request, workspace),
            "can_unit_reports": can_unit_reports,
            "can_team": has_permission(request.user, workspace, "Dashboard.Team.View", request=request),
            "can_manage_defaults": True,
        })

    def put(self, request, slug, role_id):
        workspace = self.workspace(slug)
        role = get_object_or_404(OrganizationRole, workspace=workspace, id=role_id, is_active=True)
        row = save_layout(workspace, request.user, request.data.get("tabs"), request.data.get("revision"), role=role, request=request)
        return Response({"role": str(role.id), "tabs": row.tabs, "revision": row.revision})


class DashboardTabCreateEndpoint(EngineAPIView):
    def post(self, request, slug, role_id=None):
        workspace = self.workspace(slug)
        role = get_object_or_404(OrganizationRole, workspace=workspace, id=role_id, is_active=True) if role_id else None
        row, tab_id = add_tab(workspace, request.user, request.data.get("tabs"), request.data.get("revision"),
            title=request.data.get("title", ""), copy_id=request.data.get("copy_id"), owner=request.data.get("owner"), role=role, request=request)
        return Response({"tabs": row.tabs, "revision": row.revision, "tab_id": tab_id}, status=201)


class DashboardWidgetEndpoint(EngineAPIView):
    def post(self, request, slug):
        workspace = self.workspace(slug)
        widget = request.data.get("widget")
        if not isinstance(widget, dict):
            raise ValidationError("ویجت معتبر نیست.")
        return Response(widget_data(widget, request, workspace))


class DashboardWidgetCreateEndpoint(EngineAPIView):
    def post(self, request, slug, role_id=None):
        workspace = self.workspace(slug)
        role = get_object_or_404(OrganizationRole, workspace=workspace, id=role_id, is_active=True) if role_id else None
        if (
            not role
            and request.data.get("type") == "unit-reports"
            and not has_permission(request.user, workspace, "Dashboard.Personal.Manage", request=request)
        ):
            row = edit_report_cards(
                workspace, request.user, request.data.get("tabs"), request.data.get("revision"), request, add=True
            )
            tab = reports_only_tab(row)
            return Response(
                {"tabs": [tab], "revision": row.revision, "widget_id": tab["widgets"][0]["id"], "tab_id": tab["id"]},
                status=201,
            )
        row, widget, tab = add_widget(
            workspace, request.user, request.data.get("type"), request.data.get("tab_id"),
            request.data.get("tabs"), request.data.get("revision"), role=role, request=request,
        )
        return Response({"tabs": row.tabs, "revision": row.revision, "widget_id": widget["id"], "tab_id": tab["id"]}, status=201)


class DashboardTeamEndpoint(EngineAPIView):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        options = request.query_params.dict()
        options["descendants"] = options.get("descendants") == "true"
        data = team_cards(workspace, request.user, request, options)
        return Response(data)


def _issue_idle_alerts(workspace, manager, result):
    # Daily summaries are sent only by the scheduled task, never by a page read.
    return


class DashboardTeamSettingsEndpoint(EngineAPIView):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        if not has_permission(request.user, workspace, "Dashboard.Team.View", request=request):
            raise PermissionDenied()
        row = settings_for(workspace, request.user)
        return Response({"rules": row.rules, "alert_enabled": row.alert_enabled, "alert_minutes": row.alert_minutes, "workday_start": row.workday_start, "workday_end": row.workday_end, "capacity": row.capacity})

    def put(self, request, slug):
        workspace = self.workspace(slug)
        row = save_team_settings(workspace, request.user, request.data, request)
        return Response({"rules": row.rules, "alert_enabled": row.alert_enabled, "alert_minutes": row.alert_minutes})

    def post(self, request, slug):
        workspace = self.workspace(slug)
        if not has_permission(request.user, workspace, "Dashboard.Team.Rules", request=request):
            raise PermissionDenied()
        rules = validate_rules(request.data.get("rules"))
        cards = team_cards(workspace, request.user, request, {"descendants": request.data.get("descendants", False)})["cards"]
        return Response({"cards": [{"id": card["id"], **color_for(card, rules)} for card in cards]})


def _target(workspace, manager, user_id, request):
    if not has_permission(manager, workspace, "Dashboard.Team.View", request=request):
        raise PermissionDenied()
    units, _ = subordinate_units(workspace, manager, True)
    membership = OrganizationUnitMember.objects.filter(unit_id__in=units, user_id=user_id, is_active=True, user__is_active=True).select_related("user").first()
    if not membership or membership.user_id == manager.id:
        raise PermissionDenied("این فرد در زیرمجموعهٔ شما نیست.")
    return membership.user


class DashboardTeamDetailEndpoint(EngineAPIView):
    def get(self, request, slug, user_id):
        workspace = self.workspace(slug)
        # The company-wide card list is the read scope. Management actions below
        # still require their own permissions and organizational target scope.
        cards = team_cards(workspace, request.user, request, request.query_params.dict(), detail_user_id=user_id)["cards"]
        card = next((row for row in cards if row["id"] == str(user_id)), None)
        if not card:
            raise NotFound("این عضو دیگر در فهرست کارت‌های تیم نیست؛ فهرست را تازه‌سازی کنید.")
        events = EntityEvent.objects.filter(workspace=workspace, created_by_id=user_id, created_at__gte=timezone.now()-timedelta(days=7))
        _, project_ids, _ = team_scope(workspace, request.user, request)
        selected_project = request.query_params.get("project")
        project_ids = [selected_project] if selected_project else project_ids
        if project_ids is not None:
            events = events.filter(record_id__in=Issue.objects.filter(workspace=workspace, project_id__in=project_ids).values("id"))
        events = events.values("created_at")
        dates = {}
        for event in events:
            key = event["created_at"].date().isoformat()
            dates[key] = dates.get(key, 0) + 1
        return Response({"card": card, "week_activity": dates, "hours_logged": None})

    def patch(self, request, slug, user_id):
        workspace = self.workspace(slug)
        target = _target(workspace, request.user, user_id, request)
        if not has_permission(request.user, workspace, "Dashboard.Team.Rules", request=request):
            raise PermissionDenied()
        capacity = request.data.get("capacity")
        if not isinstance(capacity, int) or isinstance(capacity, bool) or not 1 <= capacity <= 1000:
            raise ValidationError("ظرفیت باید عددی بین ۱ تا ۱۰۰۰ باشد.")
        with transaction.atomic():
            settings = settings_for(workspace, target)
            before = {"capacity": settings.capacity}
            settings.capacity = capacity
            settings.save(update_fields=["capacity"])
            emit_definition(workspace, request.user, "dashboard.team_capacity_changed", settings, before, {"capacity": capacity})
        return Response({"capacity": capacity})


class DashboardTeamAssignEndpoint(EngineAPIView):
    def post(self, request, slug, user_id):
        workspace = self.workspace(slug)
        target = _target(workspace, request.user, user_id, request)
        if not has_permission(request.user, workspace, "Dashboard.Team.Assign", request=request):
            raise PermissionDenied()
        data = team_cards(workspace, request.user, request, {"descendants": True})
        card = next(row for row in data["cards"] if row["id"] == str(target.id))
        if card["presence"] == "absent" and request.data.get("confirm_absent") is not True:
            return Response({"warning": "این فرد غایب است؛ پیش از ارجاع تأیید کنید.", "substitute": card["substitute"]}, status=409)
        entity = get_object_or_404(EntityType, workspace=workspace, code="ticket", parent__isnull=True)
        identifier = request.data.get("task_id")
        row, _ = get_record(entity, request.user, identifier, request)
        from plane.app.services.ticket_core import refer

        refer(workspace, request.user, identifier, {"user_id": str(target.id), "reason": request.data.get("reason", "")}, request)
        row, native = get_record(entity, request.user, identifier, request)
        return Response(record_payload(entity, request.user, row, native, request))


class DashboardTeamRemindEndpoint(EngineAPIView):
    def post(self, request, slug, user_id):
        workspace = self.workspace(slug)
        target = _target(workspace, request.user, user_id, request)
        if not has_permission(request.user, workspace, "Dashboard.Team.Remind", request=request):
            raise PermissionDenied()
        from plane.app.services.crm_notifications import notify_members
        notify_members(workspace.id, [target.id], actor_id=request.user.id,
            sender="crm:dashboard-team", entity_name="team_reminder", entity_id=target.id,
            title="یادآوری مدیر",
            message=str(request.data.get("message", "لطفاً وضعیت کارهای خود را بررسی کنید."))[:500],
            data={"manager": str(request.user.id)})
        return Response({"sent": True}, status=201)
