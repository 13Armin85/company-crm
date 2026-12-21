from django.utils import timezone
import pytest

from plane.app.services.access_control import has_permission
from plane.app.services.dashboard_team import team_cards
from plane.db.models import EntityRecord, Issue, OrganizationPermission, RolePermission, UserPermissionException, OrganizationRole
from .test_ticket_five import org, ticket, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_organizational_manager_widget_loads_and_preserves_role_grant_without_project_responsibility(org):
    from plane.db.models import UserOrganizationRole

    workspace, manager = org['workspace'], org['manager']
    programmer = OrganizationRole.objects.create(workspace=workspace, name='برنامه نویسان شهرسازی')
    UserOrganizationRole.objects.create(workspace=workspace, user=org['employee'], role=programmer)
    grant(manager, 'Dashboard.Team.View', 'Dashboard.Personal.Manage')
    result = team_cards(workspace, manager)
    ids = {card['id'] for card in result['cards']}
    assert str(org['employee'].id) in ids
    assert str(org['outsider'].id) not in ids
    assert str(org['admin'].id) not in ids
    client = client_for(manager)
    base = f'/api/workspaces/{workspace.slug}/dashboard/'
    assert client.get(base).data['can_team']
    assert client.get(base + 'team/').status_code == 200
    assert client.get(base + 'team/settings/').status_code == 200
    assert client.get(base + f'team/members/{org["employee"].id}/').status_code == 200
    assert client.get(base + f'team/members/{org["outsider"].id}/').status_code == 404


def test_team_widget_explicit_permission_can_be_removed_added_and_denied(org):
    workspace, manager = org['workspace'], org['manager']
    permission = OrganizationPermission.objects.get(workspace=workspace, code='Dashboard.Team.View')
    role = OrganizationRole.objects.get(workspace=workspace, name=f'role-{manager.username}')
    for enabled in (True, False, True):
        if enabled:
            RolePermission.objects.get_or_create(role=role, permission=permission)
        else:
            RolePermission.objects.filter(role=role, permission=permission).delete()
        assert has_permission(manager, workspace, 'Dashboard.Team.View') is enabled
        response = client_for(manager).get(f'/api/workspaces/{workspace.slug}/dashboard/team/')
        assert response.status_code == (200 if enabled else 403)
    deny = UserPermissionException.objects.create(workspace=workspace, user=manager, permission=permission, effect='DENY')
    assert not has_permission(manager, workspace, 'Dashboard.Team.View')
    deny.delete()
    assert has_permission(manager, workspace, 'Dashboard.Team.View')


def test_all_current_widget_grantees_receive_a_valid_empty_or_populated_result(org):
    workspace = org['workspace']
    for actor in (org['manager'], org['upper'], org['outsider'], org['employee']):
        grant(actor, 'Dashboard.Team.View')
        response = client_for(actor).get(f'/api/workspaces/{workspace.slug}/dashboard/team/')
        assert response.status_code == 200, response.data
        assert isinstance(response.data['cards'], list)
    assert team_cards(workspace, org['outsider'])['cards'] == []


def test_overdue_action_center_returns_ticket_number_and_subject_with_numeric_fallback(org):
    workspace, actor = org['workspace'], org['employee']
    row = ticket(org, actor, name='موضوع تیکت عقب افتاده')
    now = timezone.now()
    Issue.objects.filter(pk=row.pk).update(status='in_progress', target_minutes=60,
        target_started_at=now-timezone.timedelta(hours=2), target_anchor_at=now-timezone.timedelta(hours=2),
        target_at=now-timezone.timedelta(hours=1))
    record = EntityRecord.objects.get(workspace=workspace, entity__code='ticket', source_id=row.pk)
    EntityRecord.objects.filter(pk=record.pk).update(number='TT12345')
    path = f'/api/workspaces/{workspace.slug}/ticket-deadlines/action-center/'
    response = client_for(actor).get(path)
    assert response.status_code == 200, response.data
    summary = next(item for item in response.data['overdue'] if item['id'] == str(row.id))
    assert summary['number'] == 'TT12345'
    assert summary['title'] == row.name
    EntityRecord.objects.filter(pk=record.pk).update(number='')
    summary = next(item for item in client_for(actor).get(path).data['overdue'] if item['id'] == str(row.id))
    assert summary['number'] == f'#{row.sequence_id}'
    assert str(row.id) not in summary['number'] + summary['title']
