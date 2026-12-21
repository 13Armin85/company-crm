"""Project managers must already be active members; assignment never enrols users."""
import pytest
from django.utils import timezone

from plane.app.serializers.project import ProjectSerializer
from plane.api.serializers.project import ProjectCreateSerializer, ProjectUpdateSerializer, ProjectSerializer as PublicProjectSerializer
from plane.app.services.project_responsibility import responsible_projects, set_responsibles
from plane.app.services.project_visibility import visible_projects
from plane.db.models import Project, ProjectMember, WorkspaceMember
from .test_ticket_five import org, client_for
from .test_project_desk_reclaim import scope, endpoint

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_candidate_must_be_added_first_even_when_actor_is_admin(scope, org):
    w, owner, lead, user, project, other, *_ = scope
    candidate = org['delegate']
    ProjectMember.objects.create(workspace=w, project=project, member=org['admin'], role=20)
    ProjectMember.objects.create(workspace=w, project=other, member=candidate, role=15)
    client = client_for(org['admin'])
    url = endpoint(w, project)
    before = ProjectMember.all_objects.filter(member=candidate).count()
    assert str(candidate.pk) not in {row['id'] for row in client.get(url).data['options']}
    response = client.put(url, {'responsible_ids': [str(lead.pk), str(candidate.pk)]}, format='json')
    assert response.status_code == 400, response.data
    assert not project.responsibles.exists()
    assert ProjectMember.all_objects.filter(member=candidate).count() == before
    membership = ProjectMember.objects.create(workspace=w, project=project, member=candidate, role=5)
    assert str(candidate.pk) in {row['id'] for row in client.get(url).data['options']}
    assert client.put(url, {'responsible_ids': [str(candidate.pk)]}, format='json').status_code == 200
    membership.refresh_from_db()
    assert membership.role == 5  # Manager assignment must not silently change compatibility membership.


@pytest.mark.parametrize('invalid', ['project_inactive', 'project_deleted', 'workspace_inactive', 'workspace_deleted', 'user_inactive', 'bot'])
def test_ineligible_members_are_hidden_and_cannot_be_assigned(scope, invalid):
    w, owner, lead, user, project, *_ = scope
    member = ProjectMember.objects.get(project=project, member=lead)
    if invalid.startswith('project_'):
        ProjectMember.objects.filter(pk=member.pk).update(**({'is_active': False} if invalid.endswith('inactive') else {'deleted_at': timezone.now()}))
    elif invalid.startswith('workspace_'):
        WorkspaceMember.objects.filter(workspace=w, member=lead).update(**({'is_active': False} if invalid.endswith('inactive') else {'deleted_at': timezone.now()}))
    else:
        type(lead).objects.filter(pk=lead.pk).update(**({'is_active': False} if invalid == 'user_inactive' else {'is_bot': True}))
    project.responsibles.add(lead)  # Legacy relationships must not bypass membership validation.
    response = client_for(owner).get(endpoint(w, project))
    assert response.status_code == 200
    assert str(lead.pk) not in response.data['responsible_ids']
    assert str(lead.pk) not in {row['id'] for row in response.data['options']}
    assert client_for(owner).put(endpoint(w, project), {'responsible_ids': [str(lead.pk)]}, format='json').status_code == 400


@pytest.mark.parametrize('serializer_class', [ProjectSerializer, ProjectUpdateSerializer, PublicProjectSerializer])
def test_every_project_update_serializer_validates_membership(scope, org, serializer_class):
    w, owner, lead, user, project, *_ = scope
    for candidate, valid in [(org['delegate'], False), (lead, True), (None, True)]:
        serializer = serializer_class(project, data={'project_lead': str(candidate.pk) if candidate else None}, partial=True, context={'workspace_id': w.pk})
        assert serializer.is_valid() is valid, serializer.errors
        if valid:
            serializer.save()
            project.refresh_from_db()
            assert project.project_lead_id == (candidate.pk if candidate else None)
        else:
            assert 'project_lead' in serializer.errors


@pytest.mark.parametrize('serializer_class', [ProjectSerializer, ProjectCreateSerializer, PublicProjectSerializer])
def test_project_creation_does_not_enrol_selected_manager(scope, serializer_class):
    w, owner, lead, user, project, *_ = scope
    serializer = serializer_class(data={'name': 'New project', 'project_lead': str(lead.pk)}, context={'workspace_id': w.pk})
    assert not serializer.is_valid()
    assert 'project_lead' in serializer.errors
    assert not Project.objects.filter(workspace=w, name='New project').exists()


def test_form_manager_options_use_the_record_membership_even_without_entity_record(scope, org):
    w, owner, lead, user, project, other, *_ = scope
    for row in (project, other):
        ProjectMember.objects.create(workspace=w, project=row, member=org['admin'], role=20)
    # Native projects can predate the dynamic form engine and have no EntityRecord.
    client = client_for(org['admin'])
    url = f'/api/workspaces/{w.slug}/engine/entities/project/options/project_lead/'
    response = client.get(url, {'record': str(project.pk)})
    assert response.status_code == 200, response.data
    assert {row['id'] for row in response.data['results']} == {str(owner.pk), str(lead.pk), str(user.pk), str(org['admin'].pk)}
    for params in [{}, {'parent': str(project.pk)}, {'resolve': 'true', 'selected': str(lead.pk)},
                   {'record': str(other.pk), 'resolve': 'true', 'selected': str(lead.pk), 'parent': str(project.pk)}]:
        result = client.get(url, params)
        assert result.status_code == 200, result.data
        assert result.data['results'] == []


@pytest.mark.parametrize('method', ['delete', 'patch', 'leave'])
def test_removing_project_member_revokes_both_management_fields(scope, org, method):
    w, owner, lead, user, project, *_ = scope
    set_responsibles(w, owner, project.pk, [str(lead.pk)])
    project.project_lead = lead
    project.save(update_fields=['project_lead'])
    member = ProjectMember.objects.get(project=project, member=lead)
    base = f'/api/workspaces/{w.slug}/projects/{project.pk}/members/'
    client = client_for(org['admin'])
    if method == 'delete':
        response = client.delete(f'{base}{member.pk}/')
    elif method == 'patch':
        response = client.patch(f'{base}{member.pk}/', {'is_active': False}, format='json')
    else:
        response = client_for(lead).post(f'{base}leave/', {}, format='json')
    assert response.status_code in (200, 204), response.data
    member.refresh_from_db()
    project.refresh_from_db()
    assert not member.is_active and project.project_lead_id is None
    assert not project.responsibles.exists()
    assert not responsible_projects(lead, w).exists()
    assert not visible_projects(Project.objects.filter(pk=project.pk), lead, w).exists()
    member.is_active = True
    member.save(update_fields=['is_active'])
    assert not responsible_projects(lead, w).exists()  # Rejoining is not a management grant.


def test_stale_responsibility_without_active_membership_has_no_visibility(scope):
    w, owner, lead, user, project, *_ = scope
    set_responsibles(w, owner, project.pk, [str(lead.pk)])
    ProjectMember.objects.filter(project=project, member=lead).update(is_active=False)
    assert not responsible_projects(lead, w).exists()
    assert not visible_projects(Project.objects.filter(pk=project.pk), lead, w).exists()
