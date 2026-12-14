"""Personal task history, including completed, archived and transferred work."""

from django.db.models import BooleanField, Case, Exists, OuterRef, Prefetch, Q, Value, When
from rest_framework.response import Response

from plane.app.permissions.crm import require_permission
from plane.app.services.project_visibility import visible_projects
from plane.app.serializers.workspace_task import WorkspaceTaskSerializer
from plane.app.serializers.personal_work import PersonalIssueSerializer
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue, IssueActivity, IssueAssignee, Notification, WorkspaceTask, Project


class TaskHistoryEndpoint(BaseAPIView):
    @require_permission("Issue.View")
    def get(self, request, slug):
        previous_assignments = IssueAssignee.all_objects.filter(
            workspace__slug=slug, issue_id=OuterRef("pk"), assignee=request.user,
        )
        assignment_events = IssueActivity.all_objects.filter(
            workspace__slug=slug, issue_id=OuterRef("pk"), field="assignees",
        ).filter(Q(old_identifier=request.user.id) | Q(new_identifier=request.user.id))
        issues = (
            Issue.objects.filter(workspace__slug=slug, project__deleted_at__isnull=True, is_draft=False)
            .filter(project_id__in=visible_projects(
                Project.objects.filter(workspace__slug=slug), request.user, slug,
            ).values("id"))
            .exclude(state__group="triage")
            .annotate(was_assigned_to_me=Exists(previous_assignments) | Exists(assignment_events))
            .filter(Q(was_assigned_to_me=True) | Q(created_by=request.user))
            .select_related("project", "state", "created_by")
            .prefetch_related(Prefetch(
                "issue_assignee", queryset=IssueAssignee.objects.select_related("assignee"),
                to_attr="current_assignments",
            ))
            .order_by("-created_at", "id")
        )
        # Assignment notifications are persisted independently of inbox read/archive
        # state. Looking at all rows also preserves history after an inbox deletion.
        task_events = Notification.all_objects.filter(
            workspace__slug=slug, receiver=request.user, entity_name="workspace_task",
            sender="crm:workspace_task", entity_identifier=OuterRef("pk"),
            data__issue_activity__field="assignees",
        ).filter(
            Q(data__issue_activity__new_identifier=str(request.user.id)) |
            Q(data__issue_activity__old_identifier=str(request.user.id))
        )
        tasks = (
            WorkspaceTask.objects.filter(workspace__slug=slug)
            .annotate(was_assigned_to_me=Case(
                When(assignee=request.user, then=Value(True)), default=Exists(task_events),
                output_field=BooleanField(),
            ))
            .filter(Q(was_assigned_to_me=True) | Q(created_by=request.user))
            .select_related("assignee", "created_by")
            .order_by("-created_at", "id")
        )
        # No date cutoff or first-page truncation: this endpoint is the user's
        # complete personal history, rather than the project work-item feed.
        return Response({
            "project_issues": PersonalIssueSerializer(issues, many=True, context={"user_id": request.user.id}).data,
            "workspace_tasks": WorkspaceTaskSerializer(tasks, many=True).data,
        }, headers={"Cache-Control": "private, no-store"})
