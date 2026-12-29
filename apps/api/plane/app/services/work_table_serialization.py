"""Presentation of an already authorized page of work; no paging or access decisions.

Project and standalone work use the same recipient source. A caller supplies
only its visible page, so serialization never expands record scope.
"""

from django.db.models import Prefetch, Value, BooleanField
from plane.db.models import Issue, IssueAssignee, State, WorkspaceTask
from .work_table_dto import ProjectTableSerializer, StandaloneTableSerializer, TablePeople


def serialize_work_rows(chunk, user, slug, project_states, *, assignment_history=None, request=None):
    from .ticket_core import category_of, deadline_badges

    ids = [row.id for row in chunk]
    from .task_notes import unread_issue_ids

    unread = {str(value) for value in unread_issue_ids(ids, user)} if ids else set()
    table_context = {"user_id": user.id, "table_people": TablePeople()}
    project_items = {
        row.id: row
        for row in Issue.objects.filter(id__in=ids, project__isnull=False)
        .annotate(
            was_assigned_to_me=assignment_history
            if assignment_history is not None
            else Value(False, output_field=BooleanField())
        )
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
    flags = {row.id: getattr(row, "was_assigned_to_me", False) for row in chunk}
    if assignment_history is None:
        for item in project_items.values():
            item.was_assigned_to_me = flags[item.id]
    project_data = {
        str(item["id"]): item
        for item in ProjectTableSerializer(list(project_items.values()), many=True, context=table_context).data
    }
    for state in (
        State.objects.filter(workspace__slug=slug, project_id__in={item.project_id for item in project_items.values()})
        .order_by("sequence", "id")
        .values("id", "project_id", "name", "group", "color", "semantic_code")
    ):
        project_states.setdefault(str(state.pop("project_id")), []).append(state)
    tasks = list(
        WorkspaceTask.all_objects.filter(id__in=ids, project__isnull=True)
        .annotate(
            was_assigned_to_me=assignment_history
            if assignment_history is not None
            else Value(False, output_field=BooleanField())
        )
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
    if assignment_history is None:
        for task in tasks:
            task.was_assigned_to_me = flags[task.id]
    task_data = {
        str(item["id"]): {**item, "archived": bool(task.archived_at)}
        for item, task in zip(StandaloneTableSerializer(tasks, many=True, context=table_context).data, tasks)
    }
    # Older administrative forms stored the selected project as a custom value.
    # Present that context without changing native scope, workflow or access.
    if task_data:
        from uuid import UUID
        from plane.db.models import EntityRecord, Project
        from .project_visibility import visible_projects

        selected = {}
        for source_id, values in EntityRecord.objects.filter(
            workspace__slug=slug,
            entity__code="ticket",
            entity__parent__isnull=True,
            subtype__code="ticket-administrative",
            source_id__in=[task.id for task in tasks],
        ).values_list("source_id", "data"):
            try:
                selected[str(source_id)] = UUID(str(values.get("project")))
            except (ValueError, TypeError, AttributeError):
                continue
        if selected:
            projects = {
                row["id"]: {**row, "id": str(row["id"])}
                for row in visible_projects(Project.objects.filter(workspace__slug=slug), user, slug)
                .filter(id__in=set(selected.values()))
                .values("id", "name", "identifier")
            }
            for identifier, project_id in selected.items():
                if project_id in projects:
                    task_data[identifier]["project_context"] = projects[project_id]
    from .work_table_columns import phone_tickets

    ticket_dates = {
        str(key): day for key, day in phone_tickets(slug).filter(source_id__in=ids)
        .values_list("source_id", "data__ticket_call_date")
    }
    results = []
    ticket_types = {
        str(row.id): {"id": str(row.type_id), "title": row.type.name} if row.type_id else None
        for row in [*project_items.values(), *tasks]
    }
    recorded_after_work = {str(row.id) for row in [*project_items.values(), *tasks] if row.recorded_work.get("late")}
    for identifier, data in [*project_data.items(), *task_data.items()]:
        if str(identifier) in ticket_dates:
            data["ticket_date"] = ticket_dates[str(identifier)]
        data["ticket_type"] = ticket_types.get(identifier)
        data["recorded_after_work"] = identifier in recorded_after_work
        data["has_unread_notes"] = identifier in unread
    from .access_control import resolve_workspace

    workspace = resolve_workspace(slug) if ids else None
    native_rows = [*project_items.values(), *tasks]
    for item in native_rows:
        item.workspace = workspace
    from .ticket_core import page_referral_capabilities
    referral_access = {str(identifier): value for identifier, value in page_referral_capabilities(native_rows, workspace, user, request).items()}
    for identifier, data in [*project_data.items(), *task_data.items()]:
        data["referral_access"] = referral_access.get(identifier)
    deadlines = deadline_badges(ids, workspace, rows=native_rows) if ids else {}
    categories = {row.id: category_of(row) for row in native_rows}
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
