from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.app.services import ticket_core as core
from plane.app.services.access_control import get_effective_permissions, has_permission
from plane.app.services.extension_access import REVIEW_PERMISSION, reviewers
from plane.db.models import (
    Issue, Notification, OrganizationPermission, OrganizationRole, OrganizationUnit,
    OrganizationUnitMember, RolePermission, UserOrganizationRole, UserPermissionException,
    Workspace, WorkspaceMember, WorkflowExtension,
)
from .test_ticket_five import org, ticket, client_for, grant
from .test_workflow_engine import org as workflow_org

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def permit(org, user, *, effect="ALLOW", **period):
    return UserPermissionException.objects.create(workspace=org["workspace"], user=user,
        permission=OrganizationPermission.objects.get(workspace=org["workspace"], code=REVIEW_PERMISSION), effect=effect, **period)


def running(org):
    issue = ticket(org, org["employee"], status="in_progress", target_minutes=60)
    now = timezone.now()
    Issue.objects.filter(pk=issue.pk).update(target_started_at=now-timedelta(hours=2), target_anchor_at=now-timedelta(hours=2), target_at=now-timedelta(minutes=1), target_calendar={"mode": "elapsed", "total": 60})
    return issue


def prefix(org):
    return f"/api/workspaces/{org['workspace'].slug}/"


@pytest.mark.parametrize("person", ["colleague", "outsider", "delegate", "upper", "manager", "admin"])
def test_any_explicitly_authorized_person_can_receive_view_and_decide(org, person, django_capture_on_commit_callbacks):
    user, workspace = org[person], org["workspace"]
    permit(org, user)
    issue = running(org)
    denied = UserPermissionException.objects.create(workspace=workspace, user=user, permission=OrganizationPermission.objects.get(workspace=workspace, code="Issue.View"), effect="DENY") if person != "admin" else None
    with django_capture_on_commit_callbacks(execute=True):
        requested = client_for(org["employee"]).post(
            prefix(org) + f"tickets/{issue.id}/extension/",
            {"minutes": 120, "reason": "کار ادامه دارد"},
            format="json",
        )
    assert requested.status_code == 201, requested.data
    extension = WorkflowExtension.objects.get(pk=requested.data["id"])
    assert set(extension.recipients.values_list("id",flat=True)) == {user.id}
    assert set(Notification.objects.filter(sender="crm:ticket:extension",entity_identifier=issue.id).values_list("receiver_id",flat=True)) == {user.id}
    inbox = client_for(user).get(prefix(org)+"ticket-extensions/inbox/")
    assert inbox.status_code == 200 and [row["id"] for row in inbox.data] == [str(extension.id)]
    review_path=prefix(org)+f"ticket-extensions/{extension.id}/decide/"
    assert client_for(user).get(review_path).status_code == 200
    if denied:
        assert not has_permission(user,workspace,"Issue.View")
        assert client_for(user).get(prefix(org)+f"tickets/{issue.id}/core/").status_code == 404
    decided=client_for(user).post(review_path,{"approve":True,"minutes":180},format="json")
    assert decided.status_code == 200, decided.data
    extension.refresh_from_db()
    assert extension.decided_by_id == user.id and extension.status == "approved"
    assert client_for(user).get(prefix(org)+"ticket-extensions/inbox/").data == []
    history=client_for(user).get(prefix(org)+"ticket-extensions/inbox/",{"status":"all"})
    assert history.status_code==200 and history.data[0]["id"]==str(extension.id)


def test_no_management_title_role_or_stored_recipient_is_an_implicit_grant(org):
    workspace=org["workspace"]
    management=OrganizationUnit.objects.create(workspace=workspace,title="مدیریت",manager=org["admin"])
    OrganizationUnitMember.objects.create(unit=management,user=org["upper"])
    assert not reviewers(workspace).exists()
    assert not has_permission(org["admin"],workspace,REVIEW_PERMISSION)
    assert REVIEW_PERMISSION not in get_effective_permissions(org["admin"],workspace)["permissions"]
    issue=running(org)
    response=client_for(org["employee"]).post(prefix(org)+f"tickets/{issue.id}/extension/",{"minutes":60,"reason":"کار"},format="json")
    assert response.status_code==400 and not WorkflowExtension.objects.filter(issue=issue).exists()
    extension=WorkflowExtension.objects.create(issue=issue,scope="ticket",requested_by=org["employee"],approver=org["admin"],minutes=60,reason="قدیمی",requested_target_at=timezone.now()+timedelta(hours=1))
    extension.recipients.add(org["manager"])
    assert not core.approver_ok(org["admin"],extension,workspace)
    assert not core.approver_ok(org["manager"],extension,workspace)


def test_grant_and_revoke_take_effect_for_existing_requests_and_deny_wins(org):
    workspace=org["workspace"]
    allow=permit(org,org["colleague"])
    issue=running(org)
    extension=core.request_extension(workspace,org["employee"],issue.id,{"minutes":60,"reason":"کار"})
    permit(org,org["outsider"])
    assert core.approver_ok(org["outsider"],extension,workspace)
    deny=permit(org,org["colleague"],effect="DENY")
    assert not core.approver_ok(org["colleague"],extension,workspace)
    path=prefix(org)+f"ticket-extensions/{extension.id}/decide/"
    assert client_for(org["colleague"]).get(path).status_code==403
    assert client_for(org["colleague"]).post(path,{"approve":True},format="json").status_code==403
    assert client_for(org["colleague"]).get(prefix(org)+"ticket-extensions/inbox/").status_code==403
    deny.is_active=False;deny.save(update_fields=["is_active"])
    assert core.approver_ok(org["colleague"],extension,workspace)
    allow.is_active=False;allow.save(update_fields=["is_active"])
    assert not core.approver_ok(org["colleague"],extension,workspace)


def test_role_grants_periods_disabled_roles_and_inactive_members(org):
    workspace=org["workspace"]
    grant(org["outsider"],REVIEW_PERMISSION)
    assert reviewers(workspace).filter(id=org["outsider"].id).exists()
    role=OrganizationRole.objects.get(workspace=workspace,name="role-outsider")
    role.is_active=False;role.save(update_fields=["is_active"])
    assert not reviewers(workspace).exists()
    now=timezone.now()
    permit(org,org["colleague"],starts_at=now+timedelta(hours=1))
    permit(org,org["delegate"],ends_at=now-timedelta(seconds=1))
    permit(org,org["upper"])
    assert set(reviewers(workspace,now).values_list("id",flat=True))=={org["upper"].id}
    WorkspaceMember.objects.filter(workspace=workspace,member=org["upper"]).update(is_active=False)
    assert not reviewers(workspace,now).exists()


def test_requester_cannot_choose_receivers_or_self_approve(org):
    permit(org,org["employee"]);permit(org,org["colleague"])
    issue=running(org)
    extension=core.request_extension(org["workspace"],org["employee"],issue.id,{"minutes":60,"reason":"کار","recipient_ids":[str(org["admin"].id)]})
    assert set(extension.recipients.values_list("id",flat=True))=={org["colleague"].id}
    assert not core.approver_ok(org["employee"],extension,org["workspace"])
    path=prefix(org)+f"ticket-extensions/{extension.id}/decide/"
    assert client_for(org["employee"]).post(path,{"approve":True},format="json").status_code==403


def test_permissions_never_cross_workspace_boundary(org):
    from .test_ticket_five import person
    foreign=Workspace.objects.create(name="Other company",slug="other-extension-company",owner=org["admin"])
    foreign_user=person(foreign,"foreign-reviewer",codes=[])
    from plane.app.services.permission_registry import sync_permission_catalog
    sync_permission_catalog(foreign)
    perm=OrganizationPermission.objects.get(workspace=foreign,code=REVIEW_PERMISSION)
    UserPermissionException.objects.create(workspace=foreign,user=foreign_user,permission=perm,effect="ALLOW")
    permit(org,org["colleague"])
    issue=running(org)
    extension=core.request_extension(org["workspace"],org["employee"],issue.id,{"minutes":60,"reason":"کار"})
    assert not core.approver_ok(foreign_user,extension,org["workspace"])
    assert client_for(foreign_user).get(prefix(org)+f"ticket-extensions/{extension.id}/decide/").status_code==403


def test_workflow_ticket_extension_uses_the_same_configured_reviewers_and_limited_inbox(workflow_org):
    from .test_workflow_engine import submitted, _work_graph, act, run_of
    org = workflow_org
    workspace, user = org["workspace"], org["colleague"]
    grant(user, REVIEW_PERMISSION)
    for code in ["Workflow.View", "Issue.View"]:
        UserPermissionException.objects.create(workspace=workspace,user=user,permission=OrganizationPermission.objects.get(workspace=workspace,code=code),effect="DENY")
    issue, instance=submitted(org,_work_graph())
    previous=run_of(instance).target_at
    response=act(org["employee"],instance,"extension",workspace,minutes=60,reason="نیاز به ادامهٔ کار")
    assert response.status_code==200,response.data
    extension=WorkflowExtension.objects.get(step_run__instance=instance,status="pending")
    assert set(extension.recipients.values_list("id",flat=True))=={user.id}
    assert Notification.objects.filter(receiver=user,sender="crm:workflow",data__crm_event__extension_id=str(extension.id)).exists()
    root=f"/api/workspaces/{workspace.slug}/"
    inbox=client_for(user).get(root+"ticket-extensions/inbox/")
    assert inbox.status_code==200 and inbox.data[0]["id"]==str(extension.id)
    path=root+f"ticket-extensions/{extension.id}/decide/"
    assert client_for(user).get(path).status_code==200
    response=client_for(user).post(path,{"approve":True,"minutes":90},format="json")
    assert response.status_code==200,response.data
    extension.refresh_from_db()
    assert extension.decided_by_id==user.id and run_of(instance).target_at>previous
    assert not has_permission(user,workspace,"Workflow.View")
    assert not has_permission(user,workspace,"Issue.View")


def test_rejection_reason_duplicate_decision_and_late_deny_are_enforced(org):
    permit(org,org["outsider"])
    issue=running(org)
    extension=core.request_extension(org["workspace"],org["employee"],issue.id,{"minutes":60,"reason":"کار"})
    path=prefix(org)+f"ticket-extensions/{extension.id}/decide/"
    client=client_for(org["outsider"])
    assert client.post(path,{"approve":False},format="json").status_code==400
    assert client.post(path,{"approve":False,"reason":"مدت کافی است"},format="json").status_code==200
    assert client.post(path,{"approve":True},format="json").status_code==400
    permit(org,org["outsider"],effect="DENY")
    assert client.get(path).status_code==403


def test_scheduled_grants_and_denies_take_effect_at_the_exact_boundary(org):
    now=timezone.now()
    permit(org,org["colleague"],starts_at=now+timedelta(hours=1),ends_at=now+timedelta(hours=2))
    assert not reviewers(org["workspace"],now).exists()
    assert reviewers(org["workspace"],now+timedelta(hours=1)).filter(id=org["colleague"].id).exists()
    assert not reviewers(org["workspace"],now+timedelta(hours=2)).exists()


def test_admin_can_assign_and_revoke_the_permission_from_existing_user_settings_api(org):
    user,workspace=org["outsider"],org["workspace"]
    permission=OrganizationPermission.objects.get(workspace=workspace,code=REVIEW_PERMISSION)
    path=prefix(org)+f"organization/users/{user.id}/exceptions/"
    assert client_for(user).post(path,{"permission":str(permission.id),"effect":"ALLOW"},format="json").status_code==403
    granted=client_for(org["admin"]).post(path,{"permission":str(permission.id),"effect":"ALLOW"},format="json")
    assert granted.status_code==201,granted.data
    assert reviewers(workspace).filter(id=user.id).exists()
    assert has_permission(user,workspace,REVIEW_PERMISSION)
    removed=client_for(org["admin"]).patch(path+str(granted.data["id"])+"/",{"effect":"DENY"},format="json")
    assert removed.status_code==200,removed.data
    assert not reviewers(workspace).filter(id=user.id).exists()
    assert not has_permission(user,workspace,REVIEW_PERMISSION)


def test_admin_can_assign_the_permission_to_any_custom_role_in_settings(org):
    role=OrganizationRole.objects.get(workspace=org["workspace"],name="role-colleague")
    permission=OrganizationPermission.objects.get(workspace=org["workspace"],code=REVIEW_PERMISSION)
    existing=list(role.role_permissions.values_list("permission_id",flat=True))
    path=prefix(org)+f"organization/roles/{role.id}/"
    response=client_for(org["admin"]).patch(path,{"permission_ids":[str(identifier) for identifier in [*existing,permission.id]]},format="json")
    assert response.status_code==200,response.data
    assert reviewers(org["workspace"]).filter(id=org["colleague"].id).exists()
    response=client_for(org["admin"]).patch(path,{"permission_ids":[str(identifier) for identifier in existing]},format="json")
    assert response.status_code==200,response.data
    assert not reviewers(org["workspace"]).filter(id=org["colleague"].id).exists()


def test_migration_registers_the_permission_without_choosing_any_person(org):
    import importlib
    from django.apps import apps
    from django.db import connection
    migration=importlib.import_module("plane.db.migrations.0198_ticket_extension_review_permission")
    before=RolePermission.objects.count()
    identifier=OrganizationPermission.objects.get(workspace=org["workspace"],code=REVIEW_PERMISSION).id
    with connection.schema_editor() as editor:
        migration.add_permission(apps,editor)
        migration.add_permission(apps,editor)
    assert RolePermission.objects.count()==before
    assert OrganizationPermission.objects.get(workspace=org["workspace"],code=REVIEW_PERMISSION).id==identifier
    assert not reviewers(org["workspace"]).exists()


def test_review_permission_alone_exposes_inbox_navigation_and_no_other_ticket_capability(org):
    user,workspace=org["outsider"],org["workspace"]
    permit(org,user)
    for code in ["Issue.View","Workflow.View","Dashboard.Personal.Manage"]:
        UserPermissionException.objects.create(workspace=workspace,user=user,permission=OrganizationPermission.objects.get(workspace=workspace,code=code),effect="DENY")
    response=client_for(user).get(prefix(org)+"navigation/")
    assert response.status_code==200
    assert any(item["path"]=="/workflow-inbox" for category in response.data["categories"] for item in category["items"])
    assert client_for(user).get(prefix(org)+"ticket-extensions/inbox/").status_code==200
    assert not has_permission(user,workspace,"Issue.View")


def test_explicit_deny_overrides_even_a_builtin_administrators_review_grant(org):
    permit(org,org["admin"])
    assert has_permission(org["admin"],org["workspace"],REVIEW_PERMISSION)
    permit(org,org["admin"],effect="DENY")
    assert not has_permission(org["admin"],org["workspace"],REVIEW_PERMISSION)
    assert not reviewers(org["workspace"]).filter(id=org["admin"].id).exists()


def test_disabled_permission_user_and_bot_are_never_reviewers(org):
    user,workspace=org["outsider"],org["workspace"]
    permit(org,user)
    user.is_active=False;user.save(update_fields=["is_active"])
    assert not reviewers(workspace).exists()
    user.is_active=True;user.is_bot=True;user.save(update_fields=["is_active","is_bot"])
    assert not reviewers(workspace).exists()
    user.is_bot=False;user.save(update_fields=["is_bot"])
    permission=OrganizationPermission.objects.get(workspace=workspace,code=REVIEW_PERMISSION)
    permission.is_active=False;permission.save(update_fields=["is_active"])
    assert not reviewers(workspace).exists()
