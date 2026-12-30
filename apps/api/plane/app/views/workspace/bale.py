from datetime import timedelta

from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.app.integrations.bale import binding
from plane.app.integrations.bale.config import bot_link, enabled
from plane.app.permissions.crm import WorkspaceScopePermission
from plane.app.services.access_control import has_permission
from plane.db.models import BaleAudit, BaleBinding, BaleChallenge, BaleConversation, BaleCursor, BaleOutbox, BaleWorkspace, Workspace


class BaleAccountEndpoint(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [WorkspaceScopePermission]

    def get(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        link = BaleBinding.objects.filter(user=request.user, workspace=workspace).select_related("account").first()
        pending = BaleChallenge.objects.filter(
            user=request.user, workspace=workspace, expires_at__gt=timezone.now(), sender_id__isnull=False
        ).first()
        return Response({
            "installed": enabled(),
            "bot_link": bot_link() if enabled() else "",
            "available": bool(binding.workspace_config(workspace) and binding.can_connect(request.user, workspace, request)),
            "can_manage": has_permission(request.user, workspace, "Bale.Manage", request=request),
            "connected": bool(link),
            "active": bool(link and link.active),
            "notifications": bool(link and link.notifications),
            "linked_at": link.linked_at if link else None,
            "last_seen_at": link.account.last_seen_at if link else None,
            "pending": {
                "label": pending.label, "expires_at": pending.expires_at, "account_hint": str(pending.sender_id)[-4:],
            } if pending else None,
        }, headers={"Cache-Control": "private, no-store"})

    def post(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        action = request.data.get("action")
        if action == "issue":
            code, expires = binding.create_challenge(request.user, workspace, request)
            return Response({"code": code, "expires_at": expires}, headers={"Cache-Control": "private, no-store"})
        if action == "confirm":
            binding.confirm(request.user, workspace, request)
        else:
            binding.settings_change(workspace, request.user, request)
        return self.get(request, slug)


class BaleAdminEndpoint(BaleAccountEndpoint):
    def workspace(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        if not has_permission(request.user, workspace, "Bale.Manage", request=request):
            raise PermissionDenied()
        return workspace

    def get(self, request, slug):
        workspace = self.workspace(request, slug)
        config = BaleWorkspace.objects.filter(workspace=workspace).first()
        counts = {
            status: BaleOutbox.objects.filter(binding__workspace=workspace, status=status).count()
            for status in BaleOutbox.Status.values
        }
        return Response({
            "enabled": bool(config and config.enabled),
            "share_details": bool(config and config.share_details),
            "counts": counts,
            "last_poll_at": BaleCursor.objects.filter(pk="bale").values_list("last_success_at", flat=True).first(),
            "connections": list(BaleBinding.objects.filter(workspace=workspace).order_by("-linked_at").values(
                "id", "user__display_name", "active", "linked_at",
            )[:100]),
            "recent": list(BaleAudit.objects.filter(workspace=workspace).order_by("-created_at").values(
                "id", "action", "outcome", "created_at",
            )[:30]),
        }, headers={"Cache-Control": "private, no-store"})

    @transaction.atomic
    def post(self, request, slug):
        workspace = self.workspace(request, slug)
        action = request.data.get("action")
        if action == "revoke":
            identifier = request.data.get("id")
            if type(identifier) is not int or identifier < 1:
                raise ValidationError("شناسهٔ اتصال معتبر نیست.")
            link = get_object_or_404(BaleBinding.objects.select_for_update(), workspace=workspace, pk=identifier)
            BaleChallenge.objects.filter(workspace=workspace, user=link.user).delete()
            link.delete()
            binding.audit(workspace, request.user, "admin.revoked", record_id=identifier)
        elif action == "retry":
            now = timezone.now()
            cutoff = now - timedelta(days=7)
            deliveries = BaleOutbox.objects.filter(
                binding__workspace=workspace, status=BaleOutbox.Status.DEAD,
                notification__isnull=False, created_at__gte=cutoff,
            ).order_by("id").values_list("id", flat=True)[:50]
            BaleOutbox.objects.filter(id__in=list(deliveries)).update(
                status=BaleOutbox.Status.PENDING, next_attempt_at=now, attempts=0, finished_at=None, last_error="",
            )
            binding.audit(workspace, request.user, "admin.retry")
        elif action == "configure":
            if type(request.data.get("enabled")) is not bool or type(request.data.get("share_details")) is not bool:
                raise ValidationError("مقادیر تنظیمات بله معتبر نیستند.")
            previous = BaleWorkspace.objects.select_for_update().filter(workspace=workspace).first()
            switched = not previous or previous.enabled != request.data["enabled"]
            BaleWorkspace.objects.update_or_create(workspace=workspace, defaults={
                "enabled": request.data["enabled"], "share_details": request.data["share_details"],
            })
            if switched:
                BaleBinding.objects.filter(workspace=workspace).update(notify_from=timezone.now())
            if not request.data["enabled"]:
                BaleConversation.objects.filter(binding__workspace=workspace).delete()
                BaleChallenge.objects.filter(workspace=workspace).delete()
            binding.audit(workspace, request.user, "admin.configured")
        else:
            raise ValidationError("عملیات مدیریتی معتبر نیست.")
        return self.get(request, slug)


class BaleChangesEndpoint(BaleAccountEndpoint):
    http_method_names = ["get", "head", "options"]

    def get(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        active = bool(binding.workspace_config(workspace) and binding.can_connect(request.user, workspace, request)
                      and BaleBinding.objects.filter(user=request.user, workspace=workspace, active=True).exists())
        revisions = {}
        if active:
            for prefix in ("event", "report", "leave", "notifications"):
                revisions[prefix] = BaleAudit.objects.filter(
                    workspace=workspace, actor=request.user, action__startswith=f"{prefix}.",
                ).aggregate(last=Max("id"))["last"] or 0
        return Response({"active": active, "revisions": revisions}, headers={"Cache-Control": "private, no-store"})
