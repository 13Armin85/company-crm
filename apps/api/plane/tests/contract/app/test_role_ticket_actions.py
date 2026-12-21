import json
from copy import deepcopy
from datetime import timedelta

import pytest
from django.utils import timezone

from plane.app.services.access_control import get_effective_permissions
from plane.app.services import ticket_core as core
from plane.db.models import EntityRecord, EntityType, FormLayout, Issue, IssueAssignee, Notification, OrganizationPermission, OrganizationRole, OrganizationUnit, OrganizationUnitMember, Project, ProjectMember, RolePermission, UserOrganizationRole, WorkflowExtension
from .test_ticket_five import org, ticket, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def url(org, path):
    return f'/api/workspaces/{org["workspace"].slug}/{path}'


def admin_role(org, user):
    role = OrganizationRole.objects.get(workspace=org["workspace"], system_key="admin")
    UserOrganizationRole.objects.create(workspace=org["workspace"], user=user, role=role)


def test_role_grants_can_be_removed_and_regranted_repeatedly_without_ghosts(org):
    client = client_for(org["admin"])
    role = OrganizationRole.objects.create(workspace=org["workspace"], name="Repeated access")
    perm = OrganizationPermission.objects.get(workspace=org["workspace"], code="Issue.ViewAll")
    for user in (org["employee"], org["colleague"]):
        UserOrganizationRole.objects.create(workspace=org["workspace"], user=user, role=role)
    endpoint = url(org, f"organization/roles/{role.id}/")
    for granted in (True, False, True, False, True):
        expected = [str(perm.id)] if granted else []
        result = client.patch(endpoint, {"permission_ids": expected}, format="json")
        assert result.status_code == 200, result.data
        assert list(map(str, result.data["permission_ids"])) == expected
        assert list(map(str, client.get(endpoint).data["permission_ids"])) == expected
        listed = client.get(url(org, "organization/roles/"))
        assert list(map(str, next(item for item in listed.data if str(item["id"]) == str(role.id))["permission_ids"])) == expected
        for user in (org["employee"], org["colleague"]):
            assert ("Issue.ViewAll" in get_effective_permissions(user, org["workspace"])["permissions"]) == granted
    assert RolePermission.objects.filter(role=role).count() == 1
    assert RolePermission.all_objects.filter(role=role).count() == 3


def test_manager_scope_includes_team_tickets_and_their_projects_without_opening_other_teams(org):
    workspace = org["workspace"]
    p = Project.objects.create(workspace=workspace, name="Team project", identifier="TEAM")
    ProjectMember.objects.create(workspace=workspace, project=p, member=org["employee"], is_active=True)
    own_team = ticket(org, assignee=org["employee"], project=p)
    hidden = ticket(org, assignee=org["outsider"], creator=org["outsider"])
    from plane.app.services.task_visibility import visible_issues
    from plane.app.services.project_visibility import visible_projects
    assert own_team.id not in visible_issues(Issue.objects.filter(workspace=workspace), org["manager"], workspace.slug).values_list("id", flat=True)
    assert not visible_projects(Project.objects.filter(pk=p.pk), org["manager"], workspace).exists()
    ProjectMember.objects.create(workspace=workspace, project=p, member=org["manager"], is_active=True)
    assert own_team.id in visible_issues(Issue.objects.filter(workspace=workspace), org["manager"], workspace.slug).values_list("id", flat=True)
    assert hidden.id not in visible_issues(Issue.objects.filter(workspace=workspace), org["manager"], workspace.slug).values_list("id", flat=True)
    assert list(visible_projects(Project.objects.filter(workspace=workspace), org["manager"], workspace.slug)) == [p]
    assert list(visible_projects(Project.objects.filter(workspace=workspace), org["manager"], workspace)) == [p]


def test_bulk_status_respects_independent_type_binding_and_readonly_policy(org):
    from plane.db.models import FieldDefinition, FormVersion
    issue = engine_ticket(org, org["employee"])
    root = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    subtype = EntityType.objects.get(workspace=org["workspace"], code="ticket-other")
    form = FormLayout.objects.get(entity=subtype)
    layout = deepcopy(FormLayout.objects.get(entity=root).published.schema)
    layout["independent"] = True
    binding = next(b for s in layout["sections"] for b in s["bindings"] if b.get("source") == "work_status")
    original = FieldDefinition.objects.get(workspace=org["workspace"], code=binding["field"])
    field = FieldDefinition.objects.create(workspace=org["workspace"], code="type_own_status", title="Type status", kind=original.kind, config=deepcopy(original.config), lookup=original.lookup)
    binding["field"] = field.code
    def publish():
        form.published = FormVersion.objects.create(layout=form, number=form.versions.order_by("-number").first().number+1, schema=deepcopy(layout))
        form.save()
    publish()
    assert core.status_payload(issue, org["employee"])["field"] == field.code
    result = client_for(org["employee"]).post(url(org, "tickets/bulk/"), {"ids": [str(issue.id)], "action": "status", "status": "in_progress"}, format="json")
    assert result.status_code == 200, result.data
    issue.refresh_from_db(); assert issue.status == "in_progress"
    binding["readonly"] = True
    publish()
    assert not core.status_payload(issue, org["employee"])["can_change"]
    result = client_for(org["employee"]).post(url(org, "tickets/bulk/"), {"ids": [str(issue.id)], "action": "status", "status": "done"}, format="json")
    assert result.status_code == 403
    issue.refresh_from_db(); assert issue.status == "in_progress"


def test_status_filter_uses_complete_catalog_even_on_empty_pages_and_filters_projects(org):
    from plane.utils.work_statuses import WORK_STATUSES
    client = client_for(org["admin"])
    result = client.get(url(org, "tasks/table/"), {"tabs": "unified", "tab": "in_progress", "options_for": "status"})
    assert result.status_code == 200
    assert result.data["options"] == [{"id": f"c:{code}", "label": title} for code, title, _ in WORK_STATUSES]
    issue = ticket(org, status="queued")
    selected = client.get(url(org, "tasks/table/"), {"tabs": "unified", "tab": "all", "column_filters": json.dumps({"status": ["c:queued"]})})
    assert {str(row["item"]["id"]) for row in selected.data["results"]} == {str(issue.id)}


def engine_ticket(org, assignee):
    response = client_for(org["admin"]).post(url(org, "engine/entities/ticket/records/"), {"subtype": "ticket-other", "values": {"title": "Bulk contract", "ticket_assignees": [str(assignee.id)]}}, format="json")
    assert response.status_code == 201, response.data
    return Issue.objects.get(pk=response.data["id"])


def test_bulk_status_and_referral_reuse_history_and_all_or_none_permissions(org):
    a, b = [engine_ticket(org, org["employee"]) for _ in range(2)]
    employee = client_for(org["employee"])
    response = employee.post(url(org, "tickets/bulk/"), {"ids": [str(a.id), str(b.id)], "action": "status", "status": "in_progress"}, format="json")
    assert response.status_code == 200, response.data
    assert set(Issue.objects.filter(id__in=[a.id,b.id]).values_list("status", flat=True)) == {"in_progress"}
    outsider = engine_ticket(org, org["outsider"])
    response = employee.post(url(org, "tickets/bulk/"), {"ids": [str(a.id), str(outsider.id)], "action": "status", "status": "done"}, format="json")
    assert response.status_code in {403, 404}, response.data
    a.refresh_from_db(); assert a.status == "in_progress"
    response = employee.post(url(org, "tickets/bulk/"), {"ids": [str(a.id), str(b.id)], "action": "refer", "user_id": str(org["colleague"].id)}, format="json")
    assert response.status_code == 200, response.data
    assert IssueAssignee.objects.filter(issue_id__in=[a.id,b.id], assignee=org["colleague"]).count() == 2
    assert all(core.referral_chain(row) for row in (a,b))


def test_bulk_status_handles_native_legacy_tickets_without_a_sidecar(org):
    issue = ticket(org, assignee=org["employee"])
    original = EntityRecord.objects.get(source_id=issue.id)
    EntityRecord.objects.filter(source_id=issue.id).delete()
    assert not EntityRecord.objects.filter(source_id=issue.id).exists()
    result = client_for(org["employee"]).post(url(org, "tickets/bulk/"), {"ids": [str(issue.id)], "action": "status", "status": "in_progress"}, format="json")
    assert result.status_code == 200, result.data
    issue.refresh_from_db(); assert issue.status == "in_progress"
    assert EntityRecord.objects.get(source_id=issue.id).id == original.id


def test_extension_selected_admins_notification_review_and_exact_elapsed_budget(org):
    from .test_extension_review_permissions import permit
    permit(org, org["admin"])
    permit(org, org["upper"])
    management = OrganizationUnit.objects.create(workspace=org["workspace"], title="مدیریت", manager=org["admin"])
    OrganizationUnitMember.objects.create(unit=management, user=org["upper"])
    admin_role(org, org["upper"])
    issue = ticket(org, assignee=org["employee"], status="in_progress", target_minutes=1440)
    now = timezone.now()
    Issue.objects.filter(pk=issue.pk).update(target_started_at=now-timedelta(days=2), target_anchor_at=now-timedelta(days=2), target_at=now-timedelta(days=1), target_calendar={"mode": "elapsed", "total": 1440})
    employee = client_for(org["employee"])
    response = employee.get(url(org, "ticket-deadlines/action-center/"))
    assert str(issue.id) in {item["id"] for item in response.data["overdue"]}
    bad = employee.post(url(org, f"tickets/{issue.id}/extension/"), {"minutes": 1440, "reason": "Delay", "recipient_ids": [str(org["colleague"].id)]}, format="json")
    assert bad.status_code == 201
    response = bad
    assert response.status_code == 201, response.data
    extension = WorkflowExtension.objects.get(pk=response.data["id"])
    assert extension.recipients.count() == 2
    notices = Notification.objects.filter(entity_identifier=issue.id, sender="crm:ticket:extension")
    assert set(notices.values_list("receiver_id",flat=True)) == {org["admin"].id,org["upper"].id}
    assert all(n.data["crm_event"]["extension_id"] == str(extension.id) for n in notices)
    assert not employee.get(url(org, "ticket-deadlines/action-center/")).data["overdue"]
    denied = client_for(org["manager"]).post(url(org, f"ticket-extensions/{extension.id}/decide/"), {"approve": True}, format="json")
    assert denied.status_code == 403
    issue.refresh_from_db(); before=issue.target_at
    decision = client_for(org["upper"]).post(url(org, f"ticket-extensions/{extension.id}/decide/"), {"approve": True, "minutes": 3000}, format="json")
    assert decision.status_code == 200, decision.data
    issue.refresh_from_db(); assert issue.target_at == before+timedelta(minutes=3000)
    assert issue.target_minutes == 4440
    duplicate = client_for(org["admin"]).post(url(org, f"ticket-extensions/{extension.id}/decide/"), {"approve": True}, format="json")
    assert duplicate.status_code == 400


def test_ticket_type_independent_form_replaces_base_and_keeps_other_types_unchanged(org):
    workspace=org["workspace"]
    base=EntityType.objects.get(workspace=workspace, code="ticket")
    subtype=EntityType.objects.get(workspace=workspace,code="ticket-other")
    form=FormLayout.objects.get(entity=subtype)
    root=FormLayout.objects.get(entity=base)
    layout=deepcopy(root.published.schema)
    layout["independent"]=True
    layout["columns"]=3
    # Keep only the mandatory title to prove the base is not appended again.
    layout["sections"]=[{"id":"own", "columns":3,"bindings":[deepcopy(next(b for s in layout["sections"] for b in s["bindings"] if b.get("source")=="name"))]}]
    client=client_for(org["admin"])
    saved=client.put(url(org,"engine/forms/ticket-other/"),{"revision":form.revision,"draft":layout},format="json")
    assert saved.status_code==200,saved.data
    published=client.post(url(org,"engine/forms/ticket-other/"),{"revision":saved.data["revision"]},format="json")
    assert published.status_code==200,published.data
    from plane.app.services.entity_schema import effective_layout
    effective=effective_layout(base,subtype)
    assert len(effective["sections"])==1 and effective["sections"][0]["id"]=="own"
    assert effective["columns"]==3
    assert effective_layout(base)==root.published.schema
