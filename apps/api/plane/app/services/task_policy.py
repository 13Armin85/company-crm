"""Assignment rules shared by the app and public API."""

from functools import wraps
from uuid import UUID

from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import UserOrganizationRole, WorkspaceMember, ProjectMember


def is_workspace_administrator(user, workspace):
    from .entity_schema import schema_request_cache

    cache = schema_request_cache.get()
    key = ("workspace-administrator", str(user.id), str(getattr(workspace, "id", workspace)))
    if cache is not None and key in cache:
        return cache[key]
    scope = {"workspace__slug": workspace} if isinstance(workspace, str) else {"workspace_id": getattr(workspace, "id", workspace)}
    result = user.is_authenticated and user.is_active and (
        WorkspaceMember.objects.filter(member=user, is_active=True, **scope).exists()
        and UserOrganizationRole.objects.filter(
            user=user, is_active=True, role__system_key="admin", role__is_active=True,
            role__deleted_at__isnull=True, **scope,
        ).exists()
    )
    if cache is not None:
        cache[key] = result
    return result


def validate_other_assignees(user, workspace, assignee_ids):
    # Self-assignment is allowed; serializers still validate workspace membership.
    return


def validate_creation_assignees(user, slug, data, *, project_id=None, assignee_field="assignee_ids", allow_routing=False, require_recipient=True):
    if is_workspace_administrator(user, slug):
        return
    if allow_routing and data.get("routing_rule_id"):
        raise PermissionDenied("انتخاب قاعدهٔ ارجاع هوشمند فقط برای مدیر سامانه مجاز است.")
    supplied = data.get(assignee_field)
    recipients = supplied if isinstance(supplied, list) else [supplied] if supplied else []
    if require_recipient and not recipients and not (allow_routing and data.get("routing_rule_id")):
        raise ValidationError({"assignee_id": "Select another active team member to receive this task."})
    if recipients and project_id:
        eligible = ProjectMember.objects.filter(
            workspace__slug=slug, project_id=project_id, member_id__in=recipients,
            is_active=True, member__is_active=True, role__gte=15,
        ).count()
        if eligible != len(set(map(str, recipients))):
            raise ValidationError({"assignee_id": "Select an active member of this project."})


def other_assignees_only(*, creating=False, assignee_field="assignee_ids", allow_routing=False):
    def decorator(handler):
        @wraps(handler)
        def wrapped(view, request, *args, **kwargs):
            slug = kwargs["slug"]
            if not creating and request.method != "PUT" and any(field in request.data for field in ("assignee_id", "assignee_ids", "assignees")):
                raise PermissionDenied("تغییر گیرنده فقط از طریق ارجاع تیکت مجاز است.")
            values = []
            for field in ("assignee_id", "assignee_ids", "assignees"):
                value = request.data.get(field)
                if value is not None:
                    values.extend(value if isinstance(value, list) else [value])
            validate_other_assignees(request.user, slug, values)
            if creating:
                validate_creation_assignees(
                    request.user, slug, request.data, project_id=kwargs.get("project_id"),
                    assignee_field=assignee_field, allow_routing=allow_routing,
                )
            return handler(view, request, *args, **kwargs)
        return wrapped
    return decorator
