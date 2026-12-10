from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from plane.app.views.base import BaseAPIView
from plane.db.models import Workspace, Project, WorkspaceMember
from rest_framework.exceptions import PermissionDenied
from plane.app.services.project_responsibility import set_responsibles, eligible_project_managers
from plane.app.services.access_audit import capture_access_change
from plane.app.services.project_visibility import visible_projects


class ProjectResponsiblesEndpoint(BaseAPIView):
    def get(self, request, slug, project_id):
        workspace = get_object_or_404(Workspace, slug=slug)
        if not request.user.is_active or not WorkspaceMember.objects.filter(workspace=workspace, member=request.user, is_active=True).exists():
            raise PermissionDenied()
        project = get_object_or_404(visible_projects(Project.objects.filter(workspace=workspace), request.user, slug), pk=project_id)
        from plane.app.services.task_policy import is_workspace_administrator
        can_manage = project.created_by_id == request.user.id or is_workspace_administrator(request.user, workspace)
        users = eligible_project_managers(workspace, project.pk)
        selected = list(map(str, users.filter(responsible_projects=project).values_list("id", flat=True)))
        if not can_manage:
            users = users.filter(responsible_projects=project)
        return Response({"responsible_ids": selected,
            "can_manage": can_manage, "options": [{"id": str(u.id), "name": u.display_name or u.username} for u in users.order_by("display_name", "id")]})

    @capture_access_change('project', 'project_id')
    def put(self, request, slug, project_id):
        workspace = get_object_or_404(Workspace, slug=slug)
        return Response(set_responsibles(workspace, request.user, project_id, request.data.get("responsible_ids"), request))
