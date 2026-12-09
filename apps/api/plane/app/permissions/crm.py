from functools import wraps

from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from plane.app.services.access_control import has_permission
from plane.app.services.task_policy import is_workspace_administrator
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import WorkspaceMember, ProjectMember, Project


class WorkspaceScopePermission(BasePermission):
    """Membership scope only; action permissions are checked by the shared engine."""

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.is_active
            and WorkspaceMember.objects.filter(
                workspace__slug=view.kwargs.get("slug"), member=request.user, is_active=True
            ).exists()
        )


class ProjectScopePermission(WorkspaceScopePermission):
    """Keep project isolation without treating Plane's stored numeric role as a grant."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        slug = view.kwargs["slug"]
        project_id = view.kwargs.get("project_id") or view.kwargs.get("pk")
        if view.kwargs.get("project_identifier"):
            project_id = (
                Project.objects.filter(workspace__slug=slug, identifier=view.kwargs["project_identifier"])
                .values_list("id", flat=True)
                .first()
            )
            if project_id is None:
                return False
        if not project_id:
            return True
        if is_workspace_administrator(request.user, slug) or (request.method in {"GET", "HEAD", "OPTIONS"} and has_permission(request.user, slug, "Issue.ViewAll", request=request)):
            return Project.objects.filter(workspace__slug=slug, id=project_id).exists()
        if ProjectMember.objects.filter(
            workspace__slug=slug, project_id=project_id, member=request.user, is_active=True,
            project__deleted_at__isnull=True,
        ).exists():
            return True
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            from plane.app.services.project_visibility import visible_projects
            return visible_projects(Project.objects.filter(workspace__slug=slug, id=project_id), request.user, slug).exists()
        return False


def require_permission(*codes):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(instance, request, *args, **kwargs):
            if isinstance(request.successful_authenticator, BaseSessionAuthentication):
                SessionAuthentication().enforce_csrf(request)
            if not all(has_permission(request.user, kwargs["slug"], code, request=request) for code in codes):
                raise PermissionDenied("You do not have permission for this action.")
            response = view_func(instance, request, *args, **kwargs)
            response["Cache-Control"] = "private, no-store"
            return response

        return wrapped

    return decorator


def require_any_permission(*codes):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(instance, request, *args, **kwargs):
            if isinstance(request.successful_authenticator, BaseSessionAuthentication):
                SessionAuthentication().enforce_csrf(request)
            if not any(has_permission(request.user, kwargs["slug"], code, request=request) for code in codes):
                raise PermissionDenied("You do not have permission for this action.")
            response = view_func(instance, request, *args, **kwargs)
            response["Cache-Control"] = "private, no-store"
            return response

        return wrapped

    return decorator
