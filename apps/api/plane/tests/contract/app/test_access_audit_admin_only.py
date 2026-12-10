"""Access history is reserved for active system administrators, regardless of grants."""
import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory
from plane.app.services.access_control import get_effective_permissions, has_permission
from plane.app.services.access_mutations import audit_access
from plane.db.models import OrganizationPermission, RolePermission, UserPermissionException, UserOrganizationRole, WorkspaceMember
from .test_ticket_five import org, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize('grant', ['none', 'role', 'exception', 'both', 'numeric_admin'])
def test_nonadministrator_cannot_read_history_with_any_grant(org, grant):
    w, user = org['workspace'], org['employee']
    permission = OrganizationPermission.objects.get(workspace=w, code='Access.Audit.View')
    if grant in ('role', 'both'):
        role = UserOrganizationRole.objects.filter(workspace=w, user=user, is_active=True).first().role
        RolePermission.objects.get_or_create(role=role, permission=permission)
    if grant in ('exception', 'both'):
        UserPermissionException.objects.create(workspace=w, user=user, permission=permission, effect='ALLOW')
    if grant == 'numeric_admin':
        WorkspaceMember.objects.filter(workspace=w, member=user).update(role=20)
    assert not get_effective_permissions(user, w)['is_admin']
    assert not has_permission(user, w, 'Access.Audit.View')
    client=client_for(user)
    url=f'/api/workspaces/{w.slug}/organization/access-log/'
    assert client.get(url).status_code==403
    assert client.get(url, {'q':'a', 'action':'user.roles'}).status_code==403


def test_all_active_system_admins_see_new_events_on_next_poll(org):
    w, first, second = org['workspace'], org['admin'], org['employee']
    role=UserOrganizationRole.objects.get(workspace=w, user=first, role__system_key='admin').role
    UserOrganizationRole.objects.get_or_create(workspace=w, user=second, role=role)
    url=f'/api/workspaces/{w.slug}/organization/access-log/'
    clients=[client_for(user) for user in [first,second]]
    before=[client.get(url) for client in clients]
    assert all(r.status_code==200 for r in before)
    request=APIRequestFactory().patch('/qa');request.user=first
    audit_access(request, w, 'user.roles', org['colleague'].id)
    for client, prior in zip(clients,before):
        response=client.get(url)
        assert response.status_code==200 and response['Cache-Control']=='private, no-store'
        assert len(response.data['results'])==len(prior.data['results'])+1
        assert response.data['results'][0]['actor']['id']==str(first.id)
    UserOrganizationRole.objects.filter(workspace=w,user=second,role=role).update(is_active=False)
    assert clients[1].get(url).status_code==403


@pytest.mark.parametrize('revocation', ['role_disabled', 'role_deleted', 'assignment_disabled', 'membership_disabled', 'user_disabled'])
def test_revoking_admin_access_blocks_the_next_request(org, revocation):
    w, user=org['workspace'],org['admin']
    url=f'/api/workspaces/{w.slug}/organization/access-log/'
    client=client_for(user)
    assert client.get(url).status_code==200
    assignment=UserOrganizationRole.objects.get(workspace=w,user=user,role__system_key='admin')
    if revocation.startswith('role_'):
        type(assignment.role).objects.filter(pk=assignment.role_id).update(**({'is_active':False} if revocation=='role_disabled' else {'deleted_at':timezone.now()}))
    elif revocation=='assignment_disabled':
        UserOrganizationRole.objects.filter(pk=assignment.pk).update(is_active=False)
    elif revocation=='membership_disabled':
        WorkspaceMember.objects.filter(workspace=w,member=user).update(is_active=False)
    else:
        user.is_active=False;user.save(update_fields=['is_active'])
    assert client.get(url).status_code==403
