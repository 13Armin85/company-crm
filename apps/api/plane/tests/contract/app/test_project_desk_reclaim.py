"""Project responsibility, server-owned shortcuts and privileged referral recall."""
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory
from rest_framework.exceptions import PermissionDenied

from plane.app.services.access_control import has_permission
from plane.app.services.project_responsibility import set_responsibles, responsible_projects
from plane.app.services.task_visibility import visible_issues
from plane.app.services.dashboard_team import team_cards
from plane.app.services.desk_shortcuts import allowed_path
from plane.app.services.ticket_reclaim import can_reclaim
from plane.app.services import ticket_core as core
from plane.app.serializers.project import ProjectSerializer
from plane.db.models import Project, ProjectMember, State, Issue, IssueAssignee, UserPermissionException, OrganizationPermission, TicketRoutingDecision, IssueType, EntityType
from .test_ticket_five import org, ticket, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture
def scope(org):
    w, owner, lead, user = org['workspace'], org['colleague'], org['outsider'], org['employee']
    project = Project.objects.create(workspace=w, name='Managed', identifier='MAN', created_by=owner)
    Project.objects.filter(pk=project.pk).update(created_by=owner)
    project.refresh_from_db()
    other = Project.objects.create(workspace=w, name='Other', identifier='OTH')
    for p in (project, other):
        ProjectMember.objects.create(project=p, member=user, workspace=w, role=15)
    ProjectMember.objects.create(project=project, member=owner, workspace=w, role=15)
    ProjectMember.objects.create(project=project, member=lead, workspace=w, role=15)
    state = State.objects.create(project=project, workspace=w, name='باز', group='unstarted')
    other_state = State.objects.create(project=other, workspace=w, name='باز', group='unstarted')
    managed = ticket(org, user, creator=org['delegate'], project=project, state=state)
    hidden = ticket(org, user, creator=org['delegate'], project=other, state=other_state)
    plain = ticket(org, user, creator=org['delegate'])
    return w, owner, lead, user, project, other, managed, hidden, plain


def endpoint(w, project):
    return f'/api/workspaces/{w.slug}/projects/{project.pk}/responsibles/'


def test_creator_and_admin_assign_remove_and_reassign_without_stale_grants(scope, org):
    w, owner, lead, user, project, other, managed, hidden, plain = scope
    client = client_for(owner)
    for ids in ([str(lead.id)], [], [str(lead.id)]):
        response = client.put(endpoint(w, project), {'responsible_ids': ids}, format='json')
        assert response.status_code == 200, response.data
        assert has_permission(lead, w, 'Dashboard.Team.View') is bool(ids)
        assert has_permission(lead, w, 'Issue.ViewManagedProjects') is bool(ids)
        assert list(responsible_projects(lead, str(w.id))) == ([project] if ids else [])
    assert ProjectMember.objects.filter(project=project, member=lead, is_active=True).exists()
    assert client_for(lead).put(endpoint(w, project), {'responsible_ids': []}, format='json').status_code == 403
    assert client_for(org['admin']).put(endpoint(w, project), {'responsible_ids': []}, format='json').status_code == 200


@pytest.mark.parametrize('bad', [None, 'not-a-list', ['bad'], ['duplicate', 'duplicate']])
def test_responsibility_rejects_bad_identifiers(scope, bad):
    w, owner, lead, user, project, *_ = scope
    if bad == ['duplicate', 'duplicate']:
        bad = [str(lead.id), str(lead.id)]
    result = client_for(owner).put(endpoint(w, project), {'responsible_ids': bad}, format='json')
    assert result.status_code == 400
    assert not project.responsibles.exists()


def test_responsibility_rejects_foreign_or_inactive_users(scope):
    w, owner, lead, user, project, *_ = scope
    for uid in (uuid4(), lead.id):
        if uid == lead.id:
            lead.is_active = False
            lead.save(update_fields=['is_active'])
        assert client_for(owner).put(endpoint(w, project), {'responsible_ids': [str(uid)]}, format='json').status_code == 400
    assert ProjectSerializer().fields['responsibles'].read_only
    assert ProjectSerializer().fields['created_by'].read_only


def test_responsible_can_browse_only_own_projects_and_revoke_immediately(scope):
    w, owner, lead, user, project, other, managed, hidden, plain = scope
    set_responsibles(w, owner, project.id, [str(lead.id)])
    ids = set(visible_issues(Issue.objects.filter(workspace=w), lead, w.slug).values_list('id', flat=True))
    assert managed.id in ids and hidden.id not in ids and plain.id not in ids
    result = client_for(lead).get(f'/api/workspaces/{w.slug}/tasks/table/?scope=all&tab=all')
    assert result.status_code == 200, result.data
    UserPermissionException.objects.create(workspace=w, user=lead, permission=OrganizationPermission.objects.get(workspace=w, code='Issue.ViewManagedProjects'), effect='DENY')
    assert not visible_issues(Issue.objects.filter(workspace=w), lead, w.slug).filter(pk=managed.pk).exists()
    set_responsibles(w, owner, project.id, [])
    assert not has_permission(lead, w, 'Dashboard.Team.View')


def test_team_cards_explicit_grant_is_preserved_without_exposing_other_projects(scope, org):
    w, owner, lead, user, project, other, managed, hidden, plain = scope
    grant(lead, 'Dashboard.Team.View')  # A bare role grant opens the widget, not company-wide data.
    assert has_permission(lead, w, 'Dashboard.Team.View')
    assert team_cards(w, lead)['cards'] == []
    set_responsibles(w, owner, project.id, [str(lead.id)])
    doing = State.objects.create(project=other, workspace=w, name='در حال انجام', group='started')
    Issue.objects.filter(pk=hidden.pk).update(state=doing)
    result = team_cards(w, lead)
    card = next(row for row in result['cards'] if row['id'] == str(user.id))
    assert card['open_count'] == 1 and card['in_progress_count'] == 0
    assert str(org['delegate'].id) not in {row['id'] for row in result['cards']}
    assert result['filters']['projects'] == [{'id': str(project.id), 'name': project.name}]
    with pytest.raises(PermissionDenied):
        team_cards(w, lead, options={'project': str(other.id)})
    admin = team_cards(w, org['admin'])
    assert str(user.id) not in {row['id'] for row in admin['cards']}
    base = f'/api/workspaces/{w.slug}/dashboard/'
    assert client_for(lead).get(base).data['can_team']
    set_responsibles(w, owner, project.id, [])
    assert client_for(lead).get(base).data['can_team']
    assert team_cards(w, lead)['cards'] == []


@pytest.mark.parametrize('as_admin', [False, True])
def test_prior_privileged_sender_reclaims_without_changing_deadline(scope, org, as_admin):
    w, owner, lead, user, project, other, managed, hidden, plain = scope
    actor = org['admin'] if as_admin else lead
    set_responsibles(w, owner, project.id, [str(lead.id)])
    IssueAssignee.objects.filter(issue=managed).delete()
    ProjectMember.objects.get_or_create(workspace=w, project=project, member=actor, defaults={'role': 20 if as_admin else 15})
    IssueAssignee.objects.create(workspace=w, project=project, issue=managed, assignee=actor)
    core.refer(w, actor, managed.id, {'user_id': str(user.id)})
    managed.refresh_from_db()
    before = (managed.target_started_at, managed.target_at, managed.target_calendar)
    assert can_reclaim(managed, actor)
    path = f'/api/workspaces/{w.slug}/tickets/{managed.pk}/reclaim/'
    response = client_for(actor).post(path, {}, format='json')
    assert response.status_code == 200, response.data
    assert set(IssueAssignee.objects.filter(issue=managed).values_list('assignee_id', flat=True)) == {actor.id}
    count = TicketRoutingDecision.objects.filter(issue=managed).count()
    assert client_for(actor).post(path, {}, format='json').status_code == 200
    assert TicketRoutingDecision.objects.filter(issue=managed).count() == count
    managed.refresh_from_db()
    assert (managed.target_started_at, managed.target_at, managed.target_calendar) == before
    assert not can_reclaim(managed, actor)


def test_reclaim_requires_both_prior_referral_and_current_privilege(scope, org):
    w, owner, lead, user, project, other, managed, hidden, plain = scope
    set_responsibles(w, owner, project.id, [str(lead.id)])
    assert not can_reclaim(managed, lead) and not can_reclaim(managed, org['admin'])
    TicketRoutingDecision.objects.create(issue=managed, referred_by=lead, assigned_user=user, outcome='referred', method='manual', response='accepted')
    assert can_reclaim(managed, lead)
    set_responsibles(w, owner, project.id, [])
    assert not can_reclaim(managed, lead)
    response = client_for(lead).post(f'/api/workspaces/{w.slug}/tickets/{managed.pk}/reclaim/', {}, format='json')
    assert response.status_code == 403


def test_shortcuts_are_server_owned_per_user_and_follow_project_access(scope, org):
    w, owner, lead, user, project, other, managed, hidden, plain = scope
    set_responsibles(w, owner, project.id, [str(lead.id)])
    path = f'/api/workspaces/{w.slug}/desk-shortcuts/'
    target = f'/sections/work/projects/{project.pk}?desk_tab=members'
    client = client_for(lead)
    item = {'to': target, 'title': 'اعضای پروژه'}
    assert client.post(path, item, format='json').status_code == 200
    assert client_for(lead).get(path).data['items'] == [item]
    assert client_for(user).get(path).data['items'] == []
    assert Project.objects.filter(pk=project.pk).exists()
    assert client.post(path, {**item, 'title': 'Updated'}, format='json').data['items'] == [{**item, 'title': 'Updated'}]
    ProjectMember.objects.filter(project=project, member=lead).update(is_active=False)
    set_responsibles(w, owner, project.id, [])
    assert client.get(path).data['items'] == []
    assert client.delete(path, item, format='json').status_code == 200


@pytest.mark.parametrize('target', ['https://evil.test', '//evil.test', '/%2fevil.test', '/projects/../settings/access', '/settings/access', '/settings/roles', '/projects/%0a', '/projects/\\evil'])
def test_shortcuts_reject_untrusted_or_unauthorized_paths(org, target):
    request = APIRequestFactory().get('/')
    request.user = org['employee']
    assert not allowed_path(request, org['workspace'], target)


def test_administrative_type_is_seeded_once_and_has_its_own_form(org):
    from plane.app.services.entity_issue_types import ensure_default_ticket_types, native_type_for_subtype
    from plane.db.models import FormLayout
    w = org['workspace']
    for _ in range(2):
        ensure_default_ticket_types(w)
    native = IssueType.objects.get(workspace=w, name='اداری')
    subtype = EntityType.objects.get(workspace=w, parent__adapter='ticket', title='اداری')
    assert native_type_for_subtype(subtype) == native
    assert FormLayout.objects.filter(entity=subtype).exists()


@pytest.mark.django_db(transaction=True)
def test_responsibility_migration_adds_relation_without_changing_projects(workspace, create_user):
    import importlib
    from django.apps import apps
    from django.db import connection
    from django.db.migrations.state import ProjectState
    project = Project.objects.create(workspace=workspace, name='Migration preserved', identifier='MIG')
    issue = Issue.objects.create(workspace=workspace, name='Preserved ticket')
    before = ProjectState.from_apps(apps)
    before.remove_field('db', 'project', 'responsibles')
    after = before.clone()
    migration = importlib.import_module('plane.db.migrations.0186_project_responsibles')
    operation = migration.Migration.operations[0]
    operation.state_forwards('db', after)
    with connection.schema_editor() as editor:
        editor.remove_field(Project, Project._meta.get_field('responsibles'))
    with connection.schema_editor() as editor:
        operation.database_forwards('db', editor, before, after)
    project.responsibles.add(create_user)
    assert project.responsibles.get() == create_user
    assert Project.objects.filter(pk=project.pk, name='Migration preserved').exists()
    assert Issue.objects.filter(pk=issue.pk, name='Preserved ticket').exists()
