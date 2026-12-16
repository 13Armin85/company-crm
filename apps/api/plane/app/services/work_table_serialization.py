"""Presentation of an already authorized page of work; no paging or access decisions.

Project and standalone work use the same recipient source. A caller supplies
only its visible page, so serialization never expands record scope.
"""

from django.db.models import Prefetch
from plane.db.models import Issue, IssueAssignee, State, Workspace, WorkspaceTask
from plane.app.serializers.personal_work import PersonalIssueSerializer
from plane.app.serializers.workspace_task import WorkspaceTaskSerializer


def serialize_work_rows(chunk, user, slug, project_states):
    from .ticket_core import category_expression, deadline_badges

    ids = [row.id for row in chunk]
    project_items = {
        row.id: row
        for row in Issue.objects.filter(id__in=ids, project__isnull=False)
        .select_related("project", "state", "type", "created_by__avatar_asset")
        .defer("description_html", "description_json", "description_binary", "description_stripped")
        .prefetch_related(
            Prefetch(
                "issue_assignee",
                queryset=IssueAssignee.objects.select_related("assignee__avatar_asset"),
                to_attr="current_assignments",
            )
        )
    }
    flags = {row.id: row.was_assigned_to_me for row in chunk}
    for item in project_items.values():
        item.was_assigned_to_me = flags[item.id]
    project_data = {
        str(item["id"]): item
        for item in PersonalIssueSerializer(list(project_items.values()), many=True, context={"user_id": user.id}).data
    }
    for state in (
        State.objects.filter(workspace__slug=slug, project_id__in={item.project_id for item in project_items.values()})
        .order_by("sequence", "id")
        .values("id", "project_id", "name", "group", "color")
    ):
        project_states.setdefault(str(state.pop("project_id")), []).append(state)
    tasks = list(
        WorkspaceTask.all_objects.filter(id__in=ids, project__isnull=True)
        .select_related("assignee__avatar_asset", "created_by__avatar_asset", "type")
        .defer("description_html", "description_json", "description_binary", "description_stripped")
        .prefetch_related(
            Prefetch(
                "issue_assignee",
                queryset=IssueAssignee.objects.select_related("assignee__avatar_asset"),
                to_attr="current_assignments",
            )
        )
    )
    for task in tasks:
        task.was_assigned_to_me = flags[task.id]
    task_data = {
        str(item["id"]): {**item, "archived": bool(task.archived_at)}
        for item, task in zip(WorkspaceTaskSerializer(tasks, many=True).data, tasks)
    }
    results = []
    ticket_types = {
        str(row.id): {"id": str(row.type_id), "title": row.type.name} if row.type_id else None
        for row in [*project_items.values(), *tasks]
    }
    for identifier, data in [*project_data.items(), *task_data.items()]:
        data["ticket_type"] = ticket_types.get(identifier)
    deadlines = deadline_badges(ids, Workspace.objects.get(slug=slug)) if ids else {}
    categories = dict(
        Issue.objects.filter(id__in=ids)
        .annotate(work_category=category_expression())
        .values_list("id", "work_category")
    )
    for row in chunk:
        if row.id in project_items:
            data = project_data[str(row.id)]
            results.append(
                {
                    "kind": "issue",
                    "item": data,
                    "deadline": deadlines.get(str(row.id)),
                    "category": categories.get(row.id),
                }
            )
        elif str(row.id) in task_data:
            results.append(
                {
                    "kind": "task",
                    "item": task_data[str(row.id)],
                    "deadline": deadlines.get(str(row.id)),
                    "category": categories.get(row.id),
                }
            )
    return results
