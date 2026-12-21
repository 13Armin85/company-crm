"""A creator and explicitly selected members are the entire event audience."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from django.utils import timezone
from plane.app.services import work_calendar_actions as actions
from plane.app.services.permission_registry import permission_registry
from plane.db.models import WorkEvent, WorkEventBookmark, WorkEventParticipant, WorkspaceMember
from .test_ticket_five import org, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]
DAY = "2027-01-09"


def path(org, suffix=""):
    return f"/api/workspaces/{org['workspace'].slug}/work-calendar/{suffix}"


def create_event(org, participants=None):
    creator = org["employee"]
    response = client_for(creator).post(path(org, "events/"), {
        "kind": "meeting", "title": "Private meeting title", "description": "Private details",
        "private_note": "Shared participant note", "visibility": "company",
        "starts_at": f"{DAY}T10:00:00+03:30", "ends_at": f"{DAY}T11:00:00+03:30",
        "participant_ids": participants if participants is not None else [str(org['colleague'].pk)],
    }, format="json")
    assert response.status_code == 201, response.data
    return response.data["event"]


@pytest.mark.parametrize("who", ["admin", "manager", "upper", "outsider"])
def test_admins_managers_and_colleagues_cannot_view_or_modify_uninvited_events(org, who):
    event = create_event(org)
    actor = org[who]
    grant(actor, "Dashboard.Personal.Manage", "WorkSchedule.ViewOwn", "WorkSchedule.ViewTeam", "WorkSchedule.ViewHierarchy") if who != "admin" else None
    client = client_for(actor)
    for scope in ("person", "company"):
        response = client.get(path(org), {"start": DAY, "end": DAY, "scope": scope})
        assert response.status_code == 200, response.data
        assert event["id"] not in {row["id"] for row in response.data["events"]}
        assert "Private meeting title" not in response.content.decode()
    detail = path(org, f"events/{event['id']}/")
    assert client.get(detail).status_code == 403
    assert client.patch(detail, {"title": "Forged edit", "reason": "test"}, format="json").status_code == 403
    assert client.post(path(org, f"events/{event['id']}/cancel/"), {"reason": "test"}, format="json").status_code == 403
    assert client.get(path(org), {"start": DAY, "end": DAY, "user": str(org['employee'].pk)}).status_code == 403
    assert client.post(path(org, "event-list/"), {"event_id": event["id"]}, format="json").status_code == 403


def test_only_selected_members_see_event_and_receive_accurate_provenance(org):
    event = create_event(org)
    for who in ("employee", "colleague"):
        payload = client_for(org[who]).get(path(org, f"events/{event['id']}/"))
        assert payload.status_code == 200, payload.data
        assert payload.data["creator"]["id"] == str(org['employee'].pk)
        assert payload.data["created_at"] and payload.data["updated_at"]
        assert payload.data["starts_at"].startswith(DAY) and payload.data["ends_at"].startswith(DAY)
        assert payload.data["can_manage"] is (who == "employee")
        assert payload.data["description"] == "Private details"
        if who == "colleague":
            assert payload.data["added_by"]["id"] == str(org['employee'].pk)
            assert payload.data["added_at"]
            assert not payload.data["is_creator"]
        calendar = client_for(org[who]).get(path(org), {"start": DAY, "end": DAY})
        assert event["id"] in {row["id"] for row in calendar.data["events"]}


def test_removing_and_readding_member_revokes_calendar_detail_bookmark_and_copy_access(org):
    event = create_event(org)
    peer = org["colleague"]
    grant(peer, "Dashboard.Personal.Manage")
    client, owner = client_for(peer), client_for(org['employee'])
    assert client.post(path(org, "event-list/"), {"event_id": event['id']}, format="json").status_code == 201
    updated = owner.patch(path(org, f"events/{event['id']}/"), {"participant_ids": [str(org['employee'].pk)], "reason": "remove"}, format="json")
    assert updated.status_code == 200, updated.data
    assert client.get(path(org, "event-list/")).data["results"] == []
    assert client.get(path(org, f"events/{event['id']}/")).status_code == 403
    assert client.post(path(org, f"events/{event['id']}/copy/"), {"date": "2027-01-10"}, format="json").status_code == 403
    updated = owner.patch(path(org, f"events/{event['id']}/"), {"participant_ids": [str(peer.pk)], "reason": "reinvite"}, format="json")
    assert updated.status_code == 200, updated.data
    assert client.get(path(org, f"events/{event['id']}/")).status_code == 200


def test_event_audience_does_not_depend_on_any_permission_entry(org):
    assert not any(code.startswith("WorkEvent.") for code in permission_registry(org['workspace']))
    event = create_event(org, [str(org['admin'].pk), str(org['upper'].pk)])
    for who in ('admin', 'upper'):
        assert client_for(org[who]).get(path(org, f"events/{event['id']}/")).status_code == 200
    member = WorkspaceMember.objects.get(workspace=org['workspace'], member=org['upper'])
    member.is_active = False
    member.save(update_fields=['is_active'])
    assert not actions.can_view_event_details(org['upper'], WorkEvent.objects.get(pk=event['id']), org['workspace'])


def test_retired_event_permissions_disappear_from_catalog_and_role_editor_without_deleting_history(org):
    import importlib
    from django.apps import apps
    from types import SimpleNamespace
    from django.db import connection
    from plane.db.models import OrganizationPermission, OrganizationRole, RolePermission
    from plane.app.serializers.organization import OrganizationRoleSerializer

    workspace=org['workspace']
    role=OrganizationRole.objects.get(workspace=workspace, system_key='admin')
    retired=[]
    for code in ('WorkEvent.Create', 'WorkEvent.Manage'):
        permission=OrganizationPermission.objects.create(workspace=workspace,code=code,name=code,category='WorkEvent')
        RolePermission.objects.create(role=role,permission=permission)
        retired.append(permission.pk)
    module=importlib.import_module('plane.db.migrations.0199_retire_event_permission_overrides')
    module.retire(apps,SimpleNamespace(connection=connection))
    assert not OrganizationPermission.objects.filter(pk__in=retired,is_active=True).exists()
    assert not set(retired).intersection(OrganizationRoleSerializer(role).data['permission_ids'])
    assert RolePermission.objects.filter(role=role,permission_id__in=retired).count()==2
    response=client_for(org['admin']).get(f'/api/workspaces/{workspace.slug}/organization/permissions/')
    assert response.status_code==200
    assert not any(row['code'].startswith('WorkEvent.') for row in response.data)
