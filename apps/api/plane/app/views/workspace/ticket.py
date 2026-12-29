"""Ticket 5 endpoints: deadline card, target, extension, delay, contact, referral, history, rules."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from plane.app.permissions.crm import require_permission
from plane.app.services import ticket_core as core
from plane.app.services.access_control import has_permission
from plane.app.services.ticket_reclaim import can_reclaim
from plane.app.services.production_deadline import production_recipients
from plane.app.services.ticket_routing import TicketRoutingService, shadowed_rules
from plane.app.services.workflow_engine import contact_channels
from plane.app.views.base import BaseAPIView
from plane.db.models import TicketRoutingRule, Workspace, WorkflowExtension


class TicketAPIView(BaseAPIView):
    def workspace(self, slug):
        return get_object_or_404(Workspace, slug=slug)


class TicketBulkEndpoint(TicketAPIView):
    @require_permission("Issue.View")
    def post(self, request, slug):
        from plane.app.services.ticket_actions import bulk_update

        return Response(bulk_update(self.workspace(slug), request.user, request.data, request))


class TicketActionCenterEndpoint(TicketAPIView):
    @require_permission("Issue.View")
    def get(self, request, slug):
        from plane.app.services.ticket_actions import action_center

        return Response(
            action_center(self.workspace(slug), request.user, request), headers={"Cache-Control": "private, no-store"}
        )


def _card(workspace, user, issue, request):
    from plane.app.services import ticket_completion

    active = core._active_referral(issue)
    from plane.db.models import EntityRecord, ProjectMember, WorkspaceMember
    from plane.app.services.task_policy import is_workspace_administrator

    stored = EntityRecord.objects.filter(source_id=issue.id).values("number", "data", "subtype__code").first() or {}
    number = stored.get("number")
    phone_values = stored.get("data") or {}
    eligible = None
    administrator = is_workspace_administrator(user, workspace)
    from plane.app.services.organizational_tasks import can_manage_ticket

    organization_manager = can_manage_ticket(user, issue, request)
    current_receivers = set(issue.issue_assignee.values_list("assignee_id", flat=True))
    if not current_receivers and issue.assignee_id:
        current_receivers.add(issue.assignee_id)
    if issue.project_id:
        eligible = set(
            map(
                str,
                ProjectMember.objects.filter(project_id=issue.project_id, is_active=True, role__gte=15).values_list(
                    "member_id", flat=True
                ),
            )
        )
    referral_targets = [
        str(row.member_id)
        for row in WorkspaceMember.objects.filter(
            workspace=workspace, is_active=True, member__is_active=True, member__is_bot=False
        ).select_related("member")
        if (eligible is None or str(row.member_id) in eligible)
        and (not organization_manager or row.member_id not in current_receivers)
        and core.can_refer_to(workspace, user, row.member, request, administrator=administrator)
    ]
    status_payload = core.status_payload(issue, user, request)
    completion = ticket_completion.context(issue, user, request, status=status_payload, include_performers=False)
    return {
        "id": str(issue.id),
        "revision": issue.revision,
        "phone_period": {
            "ticket_date": phone_values.get("ticket_call_date"),
            "date": phone_values.get("ticket_phone_date"),
            "from": phone_values.get("ticket_phone_from"),
            "to": phone_values.get("ticket_phone_to"),
        }
        if stored.get("subtype__code") in {"ticket-phone", "phone-call"}
        else None,
        "title": issue.name,
        "number": number
        or (f"{issue.project.identifier}-{issue.sequence_id}" if issue.project_id else f"#{issue.sequence_id}"),
        "progress_percent": issue.progress_percent,
        "due_date": issue.target_date.isoformat() if issue.target_date else None,
        "deadline": core.deadline_payload(issue, user, request),
        "referrals": core.referral_chain(issue),
        "active_referral": (
            {
                "id": str(active.id),
                "to_id": str(active.assigned_user_id),
                "to": core.user_name(active.assigned_user),
                "by": core.user_name(active.referred_by),
                "reason": active.reason,
                "mine": active.assigned_user_id == user.id,
            }
            if active
            else None
        ),
        "details": {**core.details_payload(issue, user, request), "customers": core.customers_of(issue, user, request)},
        "status": status_payload,
        "completion": completion,
        "read_only": not core.is_owner(issue, user, request),
        "contact_channels": contact_channels(workspace),
        "referral_targets": referral_targets,
        "production_targets": [str(identifier) for identifier in production_recipients(workspace, referral_targets)],
        # Ticket 7: a portal request offers "inform the customer" on contact and the correspondence tab.
        "portal": bool(issue.portal_account_id),
        "can": {
            **core.referral_capabilities(issue, user, request),
            "reclaim": can_reclaim(issue, user),
            "contact": core.is_owner(issue, user, request) and core.category_of(issue) != core.DONE,
        },
    }


class TicketCoreEndpoint(TicketAPIView):
    def get(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        issue = core.visible_ticket(workspace, request.user, issue_id, request)
        return Response(_card(workspace, request.user, issue, request))


class TicketCompletionEndpoint(TicketAPIView):
    def get(self, request, slug, issue_id):
        from plane.app.services import ticket_completion

        issue = core.visible_ticket(self.workspace(slug), request.user, issue_id, request)
        return Response(ticket_completion.context(issue, request.user, request))

    def post(self, request, slug, issue_id):
        from plane.app.services import ticket_completion

        workspace = self.workspace(slug)
        if not isinstance(request.data, dict):
            raise ValidationError({"rows": "اطلاعات ثبت انجام کار معتبر نیست."})
        action = request.data.get("action")
        if action == "preview":
            return Response(ticket_completion.preview(workspace, request.user, issue_id, request.data, request))
        if action not in {"record", "correct"}:
            raise ValidationError({"action": "عملیات ثبت انجام کار معتبر نیست."})
        return Response(ticket_completion.submit(
            workspace, request.user, issue_id, request.data, request, correct=action == "correct"
        ))


class TicketParentEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        issue = core.set_parent(workspace, request.user, issue_id, request.data, request)
        return Response(_card(workspace, request.user, issue, request))


class TicketTargetEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        issue = core.set_target(workspace, request.user, issue_id, request.data, request)
        return Response(core.deadline_payload(issue, request.user, request))


class TicketTypeListEndpoint(TicketAPIView):
    DEFAULT_ORDER = ("حل پشتیبانی", "خطا", "قابلیت جدید", "به‌روزرسانی", "خدمات IT", "سایر", "تماس تلفنی")

    def rows(self, workspace):
        from plane.db.models import IssueType

        rows = list(IssueType.objects.filter(workspace=workspace, is_active=True, is_epic=False))
        priority = {name: index for index, name in enumerate(self.DEFAULT_ORDER)}
        return sorted(
            rows, key=lambda row: (row.level if row.level > 0 else priority.get(row.name, 100), row.name, str(row.id))
        )

    def payload(self, workspace, request):
        can_set_target = has_permission(request.user, workspace, "Ticket.TargetSet", request=request)
        can_reorder = has_permission(request.user, workspace, "EntityType.Edit", request=request)
        return [
            {
                "id": str(row.id),
                "name": row.name,
                "target_minutes": row.target_minutes,
                "can_set_target": can_set_target,
                "can_reorder": can_reorder,
            }
            for row in self.rows(workspace)
        ]

    @require_permission("Issue.View")
    def get(self, request, slug):
        workspace = self.workspace(slug)
        return Response(self.payload(workspace, request))

    @transaction.atomic
    def patch(self, request, slug):
        from plane.db.models import EntityEvent, IssueType

        workspace = self.workspace(slug)
        if not has_permission(request.user, workspace, "EntityType.Edit", request=request):
            raise PermissionDenied("مجوز تغییر ترتیب نوع‌های تیکت را ندارید.")
        order = request.data.get("order")
        list(IssueType.objects.select_for_update().filter(workspace=workspace, is_active=True, is_epic=False))
        rows = self.rows(workspace)
        before = [str(row.id) for row in rows]
        if (
            not isinstance(order, list)
            or len(order) != len(before)
            or not all(isinstance(identifier, str) for identifier in order)
            or set(order) != set(before)
        ):
            raise ValidationError({"order": "ترتیب باید همهٔ نوع‌های فعال تیکت را دقیقاً یک‌بار شامل شود."})
        for position, identifier in enumerate(order, 1):
            IssueType.objects.filter(id=identifier, workspace=workspace).update(level=position)
        EntityEvent(
            workspace=workspace,
            entity=core.root_entity(workspace.id),
            event_type="ticket.type_order_changed",
            before=before,
            after=order,
            metadata={"actor_id": str(request.user.id)},
        ).save(created_by_id=request.user.id)
        return Response(self.payload(workspace, request))


class TicketTypeTargetEndpoint(TicketAPIView):
    def get(self, request, slug, type_id):
        workspace = self.workspace(slug)
        from plane.db.models import IssueType

        row = get_object_or_404(IssueType, workspace=workspace, id=type_id)
        return Response({"id": str(row.id), "name": row.name, "target_minutes": row.target_minutes})

    def post(self, request, slug, type_id):
        workspace = self.workspace(slug)
        row = core.set_type_target(workspace, request.user, type_id, request.data, request)
        return Response({"id": str(row.id), "name": row.name, "target_minutes": row.target_minutes})


class TicketExtensionPreviewEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        return Response(core.preview_extension(workspace, request.user, issue_id, request.data, request))


class TicketExtensionEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        row = core.request_extension(workspace, request.user, issue_id, request.data, request)
        return Response(core.serialize_extension(row, workspace), status=status.HTTP_201_CREATED)


class TicketExtensionDecisionEndpoint(TicketAPIView):
    def get(self, request, slug, extension_id):
        workspace = self.workspace(slug)
        from django.db.models import Q

        row = get_object_or_404(
            WorkflowExtension.objects.select_related(
                "issue", "requested_by", "approver", "decided_by", "step_run__instance__entity", "step_run__assignee"
            )
            .prefetch_related("recipients")
            .filter(
                Q(issue__workspace=workspace)
                | Q(step_run__instance__workspace=workspace, step_run__instance__entity__adapter__in=["ticket", "task"])
            ),
            id=extension_id,
        )
        can_review = core.approver_ok(request.user, row, workspace, request)
        if not can_review and not core.requester_can_view_extension_result(request.user, row, workspace):
            raise PermissionDenied("مجوز مشاهدهٔ این درخواست تمدید را ندارید.")
        from plane.db.models import EntityRecord

        issue = core.extension_ticket(row, workspace)
        number = (
            EntityRecord.objects.filter(workspace=workspace, entity__code="ticket", source_id=issue.id)
            .values_list("number", flat=True)
            .first()
        )
        return Response(
            {
                "id": str(issue.id),
                "title": issue.name,
                "number": number or f"#{issue.sequence_id}",
                "extension": core.serialize_extension(row, workspace),
                "can_decide": can_review and row.status == WorkflowExtension.Status.PENDING,
            },
            headers={"Cache-Control": "private, no-store"},
        )

    def post(self, request, slug, extension_id):
        workspace = self.workspace(slug)
        row = core.decide_extension(workspace, request.user, extension_id, request.data, request)
        return Response(core.serialize_extension(row, workspace))


class TicketExtensionInboxEndpoint(TicketAPIView):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        from plane.db.models import WorkspaceMember, EntityRecord

        if not WorkspaceMember.objects.filter(
            workspace=workspace, member=request.user, is_active=True, member__is_active=True
        ).exists():
            raise PermissionDenied()
        from plane.app.services.extension_access import can_review

        if not can_review(request.user, workspace):
            raise PermissionDenied("مجوز مشاهدهٔ درخواست‌های افزایش مهلت تیکت را ندارید.")
        status_filter = request.query_params.get("status", "pending")
        if status_filter not in {"pending", "approved", "rejected", "all"}:
            raise ValidationError({"status": "فیلتر وضعیت درخواست معتبر نیست."})
        rows = core.pending_extensions_for(request.user, workspace, status=status_filter)
        tickets = {row.id: core.extension_ticket(row, workspace) for row in rows}
        numbers = dict(
            EntityRecord.objects.filter(
                workspace=workspace, entity__code="ticket", source_id__in=[issue.id for issue in tickets.values()]
            ).values_list("source_id", "number")
        )
        return Response(
            [
                {
                    **core.serialize_extension(row, workspace),
                    "issue_id": str(tickets[row.id].id),
                    "issue_name": tickets[row.id].name,
                    "issue_number": numbers.get(tickets[row.id].id) or f"#{tickets[row.id].sequence_id}",
                    "history": [
                        core.serialize_extension(item, workspace)
                        for item in WorkflowExtension.objects.filter(issue_id=tickets[row.id].id)
                        .exclude(id=row.id)
                        .select_related("approver", "decided_by", "requested_by")
                    ],
                }
                for row in rows
            ]
        )


class TicketDelayReportEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        row = core.delay_report(workspace, request.user, issue_id, request.data, request)
        return Response(core.serialize_report(row, workspace), status=status.HTTP_201_CREATED)


class TicketContactEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        result = core.contact_resolve(workspace, request.user, issue_id, request.data, request)
        routed = result["routed"]
        return Response(
            {
                "contact": result["contact"],
                "routed": {"outcome": routed.outcome, "reason": routed.reason} if routed else None,
            },
            status=status.HTTP_201_CREATED,
        )


class TicketReferEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        core.refer(workspace, request.user, issue_id, request.data, request)
        try:
            issue = core.visible_ticket(workspace, request.user, issue_id, request)
        except NotFound:
            # A workflow-only recipient can lose record scope by handing the
            # ticket on. The completed referral must still return success.
            return Response({"id": str(issue_id), "visible": False}, status=status.HTTP_201_CREATED)
        return Response(_card(workspace, request.user, issue, request), status=status.HTTP_201_CREATED)


class TicketReferralResponseEndpoint(TicketAPIView):
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        core.respond_referral(workspace, request.user, issue_id, request.data, request)
        try:
            issue = core.visible_ticket(workspace, request.user, issue_id, request)
        except Exception:
            return Response({"id": str(issue_id), "visible": False})
        return Response(_card(workspace, request.user, issue, request))


class TicketHistoryEndpoint(TicketAPIView):
    def get(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        issue = core.visible_ticket(workspace, request.user, issue_id, request)
        return Response(core.history(issue, request.query_params.get("kind") or None, viewer=request.user))


class TicketAutoRouteEndpoint(TicketAPIView):
    @require_permission("Routing.Route")
    def post(self, request, slug, issue_id):
        workspace = self.workspace(slug)
        issue = core.visible_ticket(workspace, request.user, issue_id, request)
        core.require_owner(issue, request.user, request)
        with transaction.atomic():
            decision = TicketRoutingService.route_auto(issue, actor_id=request.user.id)
        return Response(
            {"outcome": decision.outcome, "reason": decision.reason, "assigned_user_id": decision.assigned_user_id},
            status=status.HTTP_201_CREATED,
        )


class RoutingRuleOrderEndpoint(TicketAPIView):
    @require_permission("Routing.Manage")
    def post(self, request, slug):
        workspace = self.workspace(slug)
        ids = request.data.get("ids")
        if not isinstance(ids, list) or not ids:
            raise ValidationError({"ids": "ترتیب قواعد را مشخص کنید."})
        rules = {str(r.id): r for r in TicketRoutingRule.objects.filter(workspace=workspace)}
        if set(map(str, ids)) != set(rules):
            raise ValidationError({"ids": "فهرست ترتیب باید همهٔ قواعد را یک‌بار شامل شود."})
        with transaction.atomic():
            for index, rule_id in enumerate(ids):
                TicketRoutingRule.objects.filter(id=rule_id).update(position=index + 1)
        return Response({"ids": ids, "shadowed": shadowed_rules(workspace.id)})


class RoutingRulePreviewEndpoint(TicketAPIView):
    @require_permission("Routing.View")
    def post(self, request, slug):
        workspace = self.workspace(slug)
        issue = core.visible_ticket(workspace, request.user, request.data.get("issue_id"), request)
        return Response(TicketRoutingService.preview(issue))

    @require_permission("Routing.View")
    def get(self, request, slug):
        workspace = self.workspace(slug)
        return Response({"shadowed": shadowed_rules(workspace.id)})


def ensure(condition, message):
    if not condition:
        raise PermissionDenied(message)
