"""Personal assistant boundaries hold even when other modules grant organization access."""
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from plane.app.services import assistant, assistant_history, assistant_policy, report_sources
from plane.app.services.access_control import has_permission
from plane.app.services.assistant_query import INTENTS, QuerySpec, parse
from plane.app.services.report_scope import people_scope
from plane.app.services.work_calendar import local_today
from plane.db.models import DailyReport, DailyReportItem, Notification, OrganizationPermission, OrganizationRole, RolePermission, UserOrganizationRole, UserPermissionException, WorkspaceMember
from .test_ticket_five import org, ticket, grant, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def personal_settings():
    cache.clear()
    with override_settings(CRM_ASSISTANT_ENABLED=True):
        yield
    cache.clear()


def request(user):
    return SimpleNamespace(user=user)


def ask(org, user, spec):
    return assistant.answer(org['workspace'], request(user), token=assistant.context_token(org['workspace'], user, spec))


def test_ordinary_member_gets_assistant_page_widget_and_personal_questions_without_reports(org):
    w, user = org['workspace'], org['employee']
    assert has_permission(user, w, 'Assistant.View')
    assert not has_permission(user, w, 'Report.View')
    assert not has_permission(user, w, 'Report.ViewAll')
    client = client_for(user)
    base = f'/api/workspaces/{w.slug}/'
    capabilities = client.get(base + 'assistant/capabilities/')
    assert capabilities.status_code == 200 and capabilities.data['mode'] == 'personal'
    keys = [row['intent'] for row in capabilities.data['capabilities']]
    assert keys[:2] == ['tickets.overdue', 'tickets.near_due']
    assert all(key in assistant_policy.PERSONAL_TITLES for key in keys)
    assert not any(key.startswith(('workload.', 'projects.', 'customers.')) for key in keys)
    assert any(row['id'] == 'assistant' for row in client.get(base + 'navigation/').data['categories'])
    dashboard = client.get(base + 'dashboard/')
    assert dashboard.status_code == 200
    assert any(row['type'] == 'assistant' for row in dashboard.data['gallery'])
    data = client.post(base + 'dashboard/widgets/data/', {'widget': {'type': 'assistant'}}, format='json')
    assert data.status_code == 200 and data.data['mode'] == 'personal'
    with pytest.raises(PermissionDenied):
        report_sources.require_view(user, w, request(user))


@pytest.mark.parametrize('person', ['employee', 'manager'])
def test_broad_report_ticket_and_manager_permissions_never_expand_personal_assistant(org, person):
    w, user = org['workspace'], org[person]
    grant(user, 'Issue.ViewAll', 'Issue.ViewUnprojected', 'Report.View', 'Report.ViewAll', 'Report.Team.View')
    own = ticket(org, user, creator=org['colleague'], name='اصفهان شخصی')
    sent = ticket(org, org['outsider'], creator=user, name='اصفهان ساخته من')
    hidden = ticket(org, org['employee'] if person == 'manager' else org['colleague'], creator=org['outsider'], name='اصفهان محرمانه')
    result = ask(org, user, QuerySpec('tickets.list'))
    assert result['status'] == 'ok', result
    assert result['table']['total'] == 2
    assert {row['link'] for row in result['table']['rows']} == {f'/edit/ticket/{own.id}', f'/edit/ticket/{sent.id}'}
    literal = assistant.answer(w, request(user), question='اصفهان')
    assert literal['table']['total'] == 2 and str(hidden.id) not in str(literal)
    scope = ask(org, user, QuerySpec('org.scope_summary'))
    assert scope['scope'] == {'team': False, 'all': False, 'people': 1}
    # The assistant constraint must not revoke existing report permissions elsewhere.
    assert len(people_scope(user, w, request=request(user)).user_ids) > 1


@pytest.mark.parametrize('scope', ['team', 'all'])
def test_direct_scope_and_signed_context_cannot_widen_even_with_report_viewall(org, scope):
    user = org['employee']
    grant(user, 'Report.ViewAll', 'Issue.ViewAll', 'Issue.ViewUnprojected')
    result = ask(org, user, QuerySpec('tickets.list', scope=scope))
    assert result['status'] == 'forbidden' and 'table' not in result
    named = ask(org, user, QuerySpec('tickets.list', person=str(org['outsider'].id)))
    assert named['status'] == 'forbidden' and 'table' not in named
    team = assistant.answer(org['workspace'], request(user), question='تعداد تیکت های همه افراد')
    assert team['status'] != 'ok'


def test_every_personal_question_example_preserves_intent_and_never_requests_team_scope(org):
    w, user = org['workspace'], org['employee']
    req = request(user)
    assistant.require_enabled(req, w)
    for key in assistant_policy.PERSONAL_TITLES:
        item = assistant_policy.capability(INTENTS[key], w, req)
        spec = parse(item['examples'][0])
        assert spec.intent == key and spec.scope not in {'all', 'team'}, item


def test_personal_briefing_contains_actionable_own_deadlines_and_no_organization_analysis(org):
    w, user = org['workspace'], org['employee']
    grant(user, 'Report.ViewAll', 'Issue.ViewAll', 'Issue.ViewUnprojected')
    own = ticket(org, user, creator=user, target_minutes=480)
    ticket(org, org['outsider'], creator=org['outsider'])
    result = assistant.briefing(w, request(user))
    assert result['mode'] == 'personal'
    metrics = {row['key']: row for row in result['metrics']}
    assert set(metrics) <= set(assistant_policy.PERSONAL_TITLES)
    assert 'workload.idle' not in metrics and 'workload.decline' not in metrics
    assert metrics['tickets.not_started']['value'] == 1
    assert metrics['tickets.not_started']['action'] == assistant.PERSONAL_ACTIONS['tickets.not_started']
    assert metrics['tickets.not_started']['evidence'][0]['link'] == f'/edit/ticket/{own.pk}'
    assert all(row['status'] == 'ok' for row in result['metrics']), result


def test_daily_report_and_notifications_stay_self_scoped_for_nonadmin_with_all_access(org):
    w, user = org['workspace'], org['manager']
    grant(user, 'Report.ViewAll', 'DailyReport.Team.View')
    today = local_today(w)
    for owner, text in [(user, 'مانع شخصی من'), (org['employee'], 'مانع محرمانه دیگری')]:
        report = DailyReport.objects.create(workspace=w, user=owner, work_date=today, status='submitted', submitted_at=timezone.now())
        DailyReportItem.objects.create(report=report, kind='blocker', text=text, needs_help=True)
        Notification.objects.create(workspace=w, receiver=owner, title=text, data={})
    items = ask(org, user, QuerySpec('daily.items'))
    assert items['status'] == 'ok' and items['table']['total'] == 1, items
    assert 'مانع شخصی من' in str(items) and 'مانع محرمانه دیگری' not in str(items)
    notices = ask(org, user, QuerySpec('notifications.pending'))
    assert notices['status'] == 'ok' and notices['table']['total'] == 1, notices
    assert 'مانع محرمانه دیگری' not in str(notices)


def test_saved_queries_and_exports_recheck_personal_scope_and_block_old_global_tokens(org):
    w, user = org['workspace'], org['employee']
    grant(user, 'Report.Export', 'Report.ViewAll', 'Issue.ViewAll', 'Issue.ViewUnprojected')
    own = ticket(org, user, creator=user, name='CSV personal')
    ticket(org, org['outsider'], creator=org['outsider'], name='CSV foreign secret')
    token = assistant.context_token(w, user, QuerySpec('tickets.list'))
    entry = assistant_history.save(w, request(user), token)
    restored = assistant_history.restore(w, request(user), entry['id'])
    assert restored['table']['total'] == 1 and str(own.pk) in str(restored)
    client = client_for(user)
    base = f'/api/workspaces/{w.slug}/assistant/'
    exported = client.post(base + 'export/', {'context': token, 'format': 'csv'}, format='json')
    assert exported.status_code == 200
    text = b''.join(exported.streaming_content).decode('utf-8-sig')
    assert 'CSV personal' in text and 'CSV foreign secret' not in text
    old_global = assistant.context_token(w, user, QuerySpec('tickets.list', scope='all'))
    assert client.post(base + 'export/', {'context': old_global, 'format': 'csv'}, format='json').status_code == 403
    with pytest.raises(PermissionDenied):
        assistant_history.save(w, request(user), old_global)


def test_admin_keeps_organization_questions_data_and_suggestions(org):
    w, admin = org['workspace'], org['admin']
    own = ticket(org, org['employee'], creator=org['employee'])
    other = ticket(org, org['outsider'], creator=org['outsider'])
    result = ask(org, admin, QuerySpec('tickets.list', scope='all'))
    assert result['status'] == 'ok' and result['table']['total'] == 2, result
    assert {row['link'] for row in result['table']['rows']} == {f'/edit/ticket/{own.pk}', f'/edit/ticket/{other.pk}'}
    capabilities = assistant.capabilities(w, request(admin))
    assert any(row['intent'] == 'workload.idle' for row in capabilities)
    assert assistant.briefing(w, request(admin))['mode'] == 'organization'


def test_admin_downgrade_invalidates_global_history_and_restricts_existing_automatic_context(org):
    w, user = org['workspace'], org['admin']
    role = OrganizationRole.objects.create(workspace=w, name='Broad reports without administrator')
    for permission in OrganizationPermission.objects.filter(workspace=w, code__in=['Issue.View', 'Issue.ViewAll', 'Issue.ViewUnprojected', 'Report.ViewAll']):
        RolePermission.objects.create(role=role, permission=permission)
    UserOrganizationRole.objects.create(workspace=w, user=user, role=role)
    ticket(org, user, creator=user)
    foreign = ticket(org, org['outsider'], creator=org['outsider'])
    global_token = assistant.context_token(w, user, QuerySpec('tickets.list', scope='all'))
    auto_token = assistant.context_token(w, user, QuerySpec('tickets.list'))
    entry = assistant_history.save(w, request(user), global_token)
    UserOrganizationRole.objects.filter(workspace=w, user=user, role__system_key='admin').update(is_active=False)
    # Broad report grants survive the downgrade, but assistant organization scope must not.
    result = assistant.answer(w, request(user), token=auto_token)
    assert result['status'] in {'ok', 'no_data'} and str(foreign.pk) not in str(result), result
    assert assistant.answer(w, request(user), token=global_token)['status'] == 'forbidden'
    assert entry['id'] not in {row['id'] for row in assistant_history.list_saved(w, request(user))}


def test_explicit_deny_inactive_members_and_nonmembers_cannot_use_assistant(org):
    w, user = org['workspace'], org['employee']
    permission = OrganizationPermission.objects.get(workspace=w, code='Assistant.View')
    UserPermissionException.objects.create(workspace=w, user=user, permission=permission, effect='DENY')
    assert not assistant.enabled(request(user), w)
    assert client_for(user).get(f'/api/workspaces/{w.slug}/assistant/capabilities/').status_code == 403
    other = org['colleague']
    WorkspaceMember.objects.filter(workspace=w, member=other).update(is_active=False)
    assert not assistant.enabled(request(other), w)
    outsider = org['outsider']
    WorkspaceMember.objects.filter(workspace=w, member=outsider).delete()
    assert not assistant.enabled(request(outsider), w)


def test_request_payload_cannot_override_the_server_selected_mode(org):
    w, user = org['workspace'], org['employee']
    response = client_for(user).post(f'/api/workspaces/{w.slug}/assistant/ask/', {'question': 'تعداد کارهای من', 'mode': 'admin'}, format='json')
    assert response.status_code == 400
