"""Work calendar: schedules, exceptions, work events, presence and confirmations.

Every endpoint re-checks access on the server; the UI only mirrors these flags.
"""

from datetime import date, datetime, time, timedelta

from django.shortcuts import get_object_or_404
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from plane.app.services import work_calendar_actions as actions
from plane.app.services import work_event_widget as event_widget
from plane.app.services.access_control import has_permission, management_relation
from plane.app.services.work_calendar import availability, calendar_zone, local_today, schedule_range
from plane.db.models import (
    OrganizationUnit,
    PresenceDeclaration,
    UserAbsence,
    WorkEvent,
    WorkHoliday,
    WorkEventBookmark,
    WorkSchedule,
    WorkScheduleException,
)
from .entity import EngineAPIView


def _range(request, workspace):
    today = local_today(workspace)
    try:
        start = date.fromisoformat(request.query_params.get("start") or today.replace(day=1).isoformat())
        end = date.fromisoformat(request.query_params.get("end") or (start + timedelta(days=41)).isoformat())
    except ValueError:
        raise ValidationError({"start": "بازهٔ تاریخ معتبر نیست."})
    if end < start or (end - start).days > actions.MAX_RANGE_DAYS:
        raise ValidationError({"end": "بازهٔ تاریخ باید حداکثر ۶۲ روز باشد."})
    return start, end


class WorkCalendarBase(EngineAPIView):
    def target(self, request, workspace, key="user"):
        user_id = request.query_params.get(key)
        return actions.member_user(workspace, user_id) if user_id else request.user


class WorkCalendarEndpoint(WorkCalendarBase):
    """Calendar layers for one person; colleagues without access get busy blocks only."""

    def get(self, request, slug):
        workspace = self.workspace(slug)
        company_view = request.query_params.get("scope") == "company"
        target = request.user if company_view else self.target(request, workspace)
        actions.member_user(workspace, request.user.id)
        start, end = _range(request, workspace)
        zone = calendar_zone(workspace)
        moment_start = datetime.combine(start, time.min, tzinfo=zone)
        moment_end = datetime.combine(end + timedelta(days=1), time.min, tzinfo=zone)
        details = target.id == request.user.id or management_relation(request.user, target, workspace, request=request) is not None
        from plane.app.services.leave_requests import managed_user_ids
        from plane.app.services.shared_calendar import holiday_map, official_holidays, shared_from
        shared = local_today(workspace) >= shared_from(workspace)
        if not shared:
            details = actions.schedule_access(request.user, target, workspace, "view", request)
        visible_ids = managed_user_ids(request.user, workspace, request) | {request.user.id}
        included = (
            Q(participant_rows__user=target, participant_rows__deleted_at__isnull=True)
            | Q(bookmarks__user=target, bookmarks__workspace=workspace, bookmarks__deleted_at__isnull=True)
        )
        if shared and target.id == request.user.id:
            included = Q(participant_rows__user_id__in=visible_ids, participant_rows__deleted_at__isnull=True) | Q(created_by_id__in=visible_ids)
        elif target.id == request.user.id:
            included |= Q(created_by=target, participant_rows__isnull=True)
        allowed = Q(participant_rows__user_id__in=visible_ids, participant_rows__deleted_at__isnull=True) | Q(created_by_id__in=visible_ids) if shared else Q()
        if company_view:
            included |= Q(visibility="company")
            allowed |= Q(visibility="company")
        events = (
            WorkEvent.objects.filter(
                workspace=workspace,
                starts_at__lt=moment_end,
                ends_at__gt=moment_start,
            )
            .filter(included)
            .filter(allowed).distinct()
            .order_by("starts_at")
        )
        if not details:
            events = events.filter(status=WorkEvent.Status.PLANNED)
        if target.id != request.user.id:
            events = events.filter(participant_rows__isnull=False)
        events = list(events.prefetch_related('participant_rows__user'))
        for event in events:
            participants = list(event.participant_rows.all())
            event._participant_ids = {row.user_id for row in participants}
            event._participant_names = {row.user_id: row.user.display_name for row in participants}
        bookmarked = set(WorkEventBookmark.objects.filter(
            workspace=workspace, user=request.user, event_id__in=[event.id for event in events]
        ).values_list("event_id", flat=True))
        can_widget = has_permission(request.user, workspace, "Dashboard.Personal.Manage", request=request)
        can_copy = has_permission(request.user, workspace, "WorkEvent.Create", request=request)
        from plane.app.services.workflow_engine import company_calendar_user
        from plane.app.services.task_policy import is_workspace_administrator
        calendar_user = company_calendar_user() if company_view else target
        segments = availability(calendar_user, moment_start, moment_end, workspace)
        custom_holidays = set(WorkHoliday.objects.filter(workspace=workspace, is_active=True, date__range=(start, end)).values_list("date", flat=True))
        payload = {
            "scope": "company" if company_view else "person",
            "can_manage_schedule": company_view and is_workspace_administrator(request.user, workspace),
            "user": {"id": str(target.id), "name": target.display_name or target.email},
            "time_zone": str(zone),
            "today": local_today(workspace).isoformat(),
            "can_view_details": details,
            "shared_from": shared_from(workspace).isoformat(),
            "holidays": [{"date": day.isoformat(), "title": title, "custom": day in custom_holidays} for day, title in sorted(holiday_map(workspace, start, end).items())],
            "holiday_years": official_holidays()["years"],
            "can_manage_holidays": has_permission(request.user, workspace, "WorkCalendar.Holiday.Manage", request=request),
            "can_schedule": actions.can_schedule_for(request.user, target, workspace, request),
            "events": [
                {
                    **actions.serialize_event(event, request.user, workspace, request, for_user=target if details else None),
                    "in_events_widget": event.id in bookmarked,
                    "can_add_to_widget": can_widget,
                    "can_copy": can_copy,
                }
                for event in events
            ],
            "availability": [
                {
                    "start": row["start"].isoformat(),
                    "end": row["end"].isoformat(),
                    "available": row["available"],
                    "reason": row["reason"] if details else None,
                    "label": "در دسترس" if row["available"] else "در دسترس نیست",
                }
                for row in segments
            ],
        }
        if not details:
            if shared:
                # Common schedule is public; personal pre-rollout schedule details are private.
                payload['days'] = [day.as_dict(zone, private=False) for day in schedule_range(target, max(start,shared_from(workspace)), end, workspace)] if end >= shared_from(workspace) else []
            return Response({**payload, "restricted": True})
        payload.update(
            {
                "restricted": False,
                "is_self": target.id == request.user.id,
                "can_edit": not shared and actions.schedule_access(request.user, target, workspace, "edit", request),
                "can_edit_past": has_permission(request.user, workspace, "WorkSchedule.EditPast", request=request),
                "can_schedule": actions.can_schedule_for(request.user, target, workspace, request),
                "days": [day.as_dict(zone) for day in schedule_range(calendar_user, start, end, workspace)],
                "exceptions": [
                    actions.serialize_exception(row)
                    for row in WorkScheduleException.objects.filter(
                        workspace=workspace, user=target, date_from__lte=end, date_to__gte=start
                    )
                ],
                "absences": [
                    {
                        "id": str(row.id),
                        "starts_at": row.starts_at.isoformat(),
                        "ends_at": row.ends_at.isoformat(),
                        "reason": row.reason,
                        "user_id": str(row.user_id),
                        "label": f"مرخصی {row.user.display_name}" if row.user_id != request.user.id else "مرخصی من",
                    }
                    for row in UserAbsence.objects.filter(
                        workspace=workspace,
                        user_id__in=visible_ids if shared and target.id == request.user.id else [target.id],
                        status=UserAbsence.Status.SCHEDULED,
                        starts_at__lt=moment_end,
                        ends_at__gt=moment_start,
                    ).select_related('user')
                ],
                "presence": [
                    actions.serialize_presence(row)
                    for row in PresenceDeclaration.objects.filter(
                        workspace=workspace, user=target, date__gte=start, date__lte=end
                    )
                ],
            }
        )
        if target.id == request.user.id:
            today = local_today(workspace)
            today_schedule = next((day for day in payload["days"] if day["date"] == today.isoformat()), None)
            if today_schedule is None:
                from plane.app.services.work_calendar import schedule_for

                today_schedule = schedule_for(target, today, workspace).as_dict(zone)
            declared = PresenceDeclaration.objects.filter(
                workspace=workspace, user=target, date=today, status=PresenceDeclaration.Status.ACTIVE
            ).first()
            payload["presence_today"] = {
                "can_declare": not today_schedule["is_working"] and declared is None,
                "is_working_day": today_schedule["is_working"],
                "declaration": actions.serialize_presence(declared) if declared else None,
            }
        return Response(payload)


class WorkCalendarPeopleEndpoint(WorkCalendarBase):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        return Response(
            {
                "people": actions.visible_people(request.user, workspace, request),
                "can_manage_defaults": has_permission(
                    request.user, workspace, "WorkSchedule.ManageDefaults", request=request
                ),
            }
        )


class WorkHolidayEndpoint(WorkCalendarBase):
    def post(self, request, slug):
        from plane.app.services.work_holidays import save
        row = save(self.workspace(slug), request.user, request.data, request)
        return Response({'id': str(row.id), 'date': row.date.isoformat(), 'title': row.title, 'is_active': row.is_active})


class WorkScheduleEndpoint(WorkCalendarBase):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        target = self.target(request, workspace)
        rows = actions.list_versions(workspace, request.user, target, request)
        return Response({"versions": [actions.serialize_version(row) for row in rows]})

    def post(self, request, slug):
        workspace = self.workspace(slug)
        target = actions.member_user(workspace, request.data.get("user") or request.user.id)
        row = actions.create_version(workspace, request.user, request.data, target=target, request=request)
        return Response(actions.serialize_version(row), status=201)


class WorkScheduleDefaultEndpoint(WorkCalendarBase):
    """Company or unit default schedules (minimal workspace default)."""

    def get(self, request, slug):
        workspace = self.workspace(slug)
        self.require(request, workspace, "WorkSchedule.ManageDefaults")
        rows = WorkSchedule.objects.filter(workspace=workspace, scope__in=["company", "unit"]).prefetch_related("days")
        return Response({"versions": [actions.serialize_version(row) for row in rows]})

    def post(self, request, slug):
        workspace = self.workspace(slug)
        scope = request.data.get("scope", "company")
        if scope not in {"company", "unit"}:
            raise ValidationError({"scope": "دامنهٔ برنامه باید شرکت یا واحد باشد."})
        unit = None
        if scope == "unit":
            unit = get_object_or_404(OrganizationUnit, workspace=workspace, id=request.data.get("unit"), is_active=True)
        row = actions.create_version(workspace, request.user, request.data, scope=scope, unit=unit, request=request)
        return Response(actions.serialize_version(row), status=201)


class WorkScheduleExceptionEndpoint(WorkCalendarBase):
    def post(self, request, slug):
        workspace = self.workspace(slug)
        target = actions.member_user(workspace, request.data.get("user") or request.user.id)
        row = actions.create_exception(workspace, request.user, target, request.data, request)
        return Response(actions.serialize_exception(row), status=201)


class WorkScheduleExceptionCancelEndpoint(WorkCalendarBase):
    def post(self, request, slug, exception_id):
        workspace = self.workspace(slug)
        row = actions.cancel_exception(workspace, request.user, exception_id, request.data, request)
        return Response(actions.serialize_exception(row))


class WorkEventEndpoint(WorkCalendarBase):
    def post(self, request, slug):
        workspace = self.workspace(slug)
        event, warnings = actions.create_event(workspace, request.user, request.data, request)
        return Response(
            {"event": actions.serialize_event(event, request.user, workspace, request), "warnings": warnings},
            status=201,
        )


class WorkEventDetailEndpoint(WorkCalendarBase):
    def get(self, request, slug, event_id):
        workspace = self.workspace(slug)
        actions.member_user(workspace, request.user.id)
        event = get_object_or_404(WorkEvent, workspace=workspace, id=event_id)
        if not actions.can_view_event_details(request.user, event, workspace, request):
            raise PermissionDenied("اجازهٔ مشاهدهٔ این رویداد را ندارید.")
        return Response(actions.serialize_event(event, request.user, workspace, request))

    def patch(self, request, slug, event_id):
        workspace = self.workspace(slug)
        event, warnings = actions.update_event(workspace, request.user, event_id, request.data, request)
        return Response(
            {"event": actions.serialize_event(event, request.user, workspace, request), "warnings": warnings}
        )


class WorkEventCancelEndpoint(WorkCalendarBase):
    def post(self, request, slug, event_id):
        workspace = self.workspace(slug)
        event = actions.cancel_event(workspace, request.user, event_id, request.data, request)
        return Response(actions.serialize_event(event, request.user, workspace, request))


class WorkEventCopyEndpoint(WorkCalendarBase):
    def post(self, request, slug, event_id):
        workspace = self.workspace(slug)
        event = event_widget.copy_event(workspace, request.user, event_id, request.data, request)
        return Response({"event": actions.serialize_event(event, request.user, workspace, request)}, status=201)


class WorkEventWidgetEndpoint(WorkCalendarBase):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        try:
            page = int(request.query_params.get("page", 1))
        except (ValueError, TypeError):
            raise ValidationError({"page": "شمارهٔ صفحه معتبر نیست."})
        if not 1 <= page <= 10000:
            raise ValidationError({"page": "شمارهٔ صفحه معتبر نیست."})
        return Response(event_widget.list_events(workspace, request.user, page, request), headers={"Cache-Control": "private, no-store"})

    def post(self, request, slug):
        workspace = self.workspace(slug)
        row = event_widget.add_event(workspace, request.user, request.data, request)
        return Response(event_widget.widget_item(row, request.user, workspace, request), status=201)


class WorkEventWidgetItemEndpoint(WorkCalendarBase):
    def patch(self, request, slug, event_id):
        workspace = self.workspace(slug)
        row = event_widget.change_event(workspace, request.user, event_id, request.data, request)
        return Response(event_widget.widget_item(row, request.user, workspace, request))

    def delete(self, request, slug, event_id):
        workspace = self.workspace(slug)
        event_widget.change_event(workspace, request.user, event_id, {}, request, remove=True)
        return Response(status=204)


class PresenceDeclarationEndpoint(WorkCalendarBase):
    def post(self, request, slug):
        workspace = self.workspace(slug)
        actions.member_user(workspace, request.user.id)
        row = actions.declare_presence(workspace, request.user, request)
        return Response(actions.serialize_presence(row), status=201)


class PresenceDeclarationCancelEndpoint(WorkCalendarBase):
    def post(self, request, slug, declaration_id):
        workspace = self.workspace(slug)
        row = actions.cancel_presence(workspace, request.user, declaration_id, request.data, request)
        return Response(actions.serialize_presence(row))


class ActivityPendingEndpoint(WorkCalendarBase):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        actions.member_user(workspace, request.user.id)
        return Response({"items": actions.pending_items(workspace, request.user)})

    def post(self, request, slug):
        workspace = self.workspace(slug)
        actions.member_user(workspace, request.user.id)
        row = actions.confirm_activity(workspace, request.user, request.data, request)
        return Response(
            {
                "id": str(row.id),
                "source_type": row.source_type,
                "source_id": str(row.source_id),
                "outcome": row.outcome,
                "summary": row.summary,
                "confirmed_at": row.confirmed_at.isoformat(),
            },
            status=201,
        )
