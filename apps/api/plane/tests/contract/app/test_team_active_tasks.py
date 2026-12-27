"""Card previews and member details must show actual, currently authorized work."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from plane.app.services.dashboard_team import active_tasks_for_members, company_workload
from plane.db.models import Issue, IssueAssignee, Project, ProjectMember, State, OrganizationRole, UserOrganizationRole
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def project_for(org, identifier, members):
    project = Project.objects.create(workspace=org['workspace'], name=identifier, identifier=identifier)
    for member in members:
        ProjectMember.objects.create(workspace=org['workspace'], project=project, member=member, role=15)
    return project


def test_current_relations_override_stale_direct_assignment_and_lists_do_not_duplicate(org):
    workspace, employee, colleague = org['workspace'], org['employee'], org['colleague']
    item = ticket(org, assignee=colleague, status='in_progress')
    Issue.objects.filter(pk=item.pk).update(assignee=employee)
    mine = ticket(org, assignee=employee, status='in_progress')
    Issue.objects.filter(pk=mine.pk).update(assignee=employee)
    direct = ticket(org, status='in_progress')
    Issue.objects.filter(pk=direct.pk).update(assignee=employee)
    for status in ('todo','review','done','testing'):
        ticket(org, assignee=employee, status=status)
    rows = active_tasks_for_members(workspace, org['admin'], [employee.pk, colleague.pk], limit=None)
    assert {row['id'] for row in rows[employee.pk]} == {str(mine.pk), str(direct.pk)}
    assert {row['id'] for row in rows[colleague.pk]} == {str(item.pk)}
    assert len(rows[employee.pk]) == 2
    assert all(row['started_at'] is None for row in rows[employee.pk])


def test_card_preview_is_bounded_and_detail_lists_every_visible_active_task(org):
    workspace, user = org['workspace'], org['employee']
    role = OrganizationRole.objects.create(workspace=workspace, name='برنامه نویس شهرسازی')
    UserOrganizationRole.objects.create(workspace=workspace, user=user, role=role)
    issues = [ticket(org, assignee=user, status='in_progress', name=f'Active {index}') for index in range(7)]
    base = f'/api/workspaces/{workspace.slug}/dashboard/team/'
    client = client_for(org['admin'])
    response = client.get(base)
    assert response.status_code == 200, response.data
    card = next(row for row in response.data['cards'] if row['id'] == str(user.pk))
    assert card['in_progress_count'] == 7 and len(card['active_tasks']) == 3
    detail = client.get(base + f'members/{user.pk}/')
    assert detail.status_code == 200, detail.data
    assert {row['id'] for row in detail.data['card']['active_tasks']} == {str(issue.pk) for issue in issues}
    assert detail.data['card']['in_progress_count'] == 7


def test_hidden_projects_do_not_leak_even_to_administrator_and_project_filter_is_exact(org):
    workspace, user, admin = org['workspace'], org['employee'], org['admin']
    allowed = project_for(org, 'ALLOWED', [user, admin])
    hidden = project_for(org, 'HIDDEN', [user])
    expected = []
    for project in (allowed, hidden):
        state = State.objects.create(workspace=workspace, project=project, name='In Progress', group='started')
        issue = ticket(org, assignee=user, project=project, state=state, name='Sensitive title')
        if project == allowed:
            expected.append(str(issue.pk))
    rows = active_tasks_for_members(workspace, admin, [user.pk], limit=None)
    assert [row['id'] for row in rows[user.pk]] == expected
    assert company_workload(workspace, viewer=admin)[user.pk]['in_progress_count'] == 1
    assert active_tasks_for_members(workspace, admin, [user.pk], project_ids=[hidden.pk]) == {}


def test_only_in_progress_statuses_are_included_with_constant_query_count(org):
    workspace, user = org['workspace'], org['employee']
    project = project_for(org, 'STATUS', [user, org['admin']])
    expected = set()
    for name in ('در حال انجام','In Progress','in_progress','in-progress','در حال تست','در دست بررسی'):
        state = State.objects.create(workspace=workspace, project=project, name=name, group='started')
        issue = ticket(org, assignee=user, project=project, state=state)
        if name not in ('در حال تست','در دست بررسی'):
            expected.add(str(issue.pk))
    ticket(org, assignee=user, status='in_progress', is_draft=True)
    with CaptureQueriesContext(connection) as captured:
        result = active_tasks_for_members(workspace, org['admin'], [user.pk], limit=None)
    assert {row['id'] for row in result[user.pk]} == expected
    sql = [query['sql'] for query in captured]
    assert sum('FROM "issue_assignees"' in query and 'SELECT' in query for query in sql) < 6
