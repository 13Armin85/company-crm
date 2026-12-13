import json
import pytest
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def table(org, user='admin', **params):
    return client_for(org[user]).get(f'/api/workspaces/{org["workspace"].slug}/tasks/table/', {
        'view':'all', 'tabs':'unified', 'tab':'all', 'include_counts':'false',
        'dashboard_filter':json.dumps({'field':'ticket_state','op':'eq','value':'done'}), **params,
    })


def test_chart_filter_matches_counts_and_each_page_of_the_primary_table(org):
    completed = {str(ticket(org, org['employee'], status='done').pk) for _ in range(12)}
    ticket(org, org['employee'], status='todo')
    first = table(org, page_size=10)
    second = table(org, page_size=10, page=2)
    assert first.status_code == second.status_code == 200, first.data
    assert first.data['count'] == second.data['count'] == 12
    assert first.data['pages'] == second.data['pages'] == 2
    assert len(first.data['results']) == 10 and len(second.data['results']) == 2
    actual = {str(row['item']['id']) for result in [first,second] for row in result.data['results']}
    assert actual == completed
    counts = table(org, counts_only='true')
    assert counts.status_code == 200
    assert counts.data['tab_counts']['all'] == counts.data['tab_counts']['closed'] == 12
    assert counts.data['tab_counts']['in_progress'] == 0


def test_chart_filter_cannot_widen_a_regular_users_visibility(org):
    own = ticket(org, org['employee'], status='done')
    ticket(org, org['outsider'], creator=org['outsider'], status='done')
    result = table(org, user='employee')
    assert result.status_code == 200, result.data
    assert {str(row['item']['id']) for row in result.data['results']} == {str(own.pk)}


@pytest.mark.parametrize('value', ['{', '[]', 'null', 'true', 'x'*20001])
def test_malformed_chart_filters_are_rejected_instead_of_showing_unfiltered_work(org,value):
    result = table(org,dashboard_filter=value)
    assert result.status_code == 400, result.data


def test_chart_filter_uses_the_same_field_validation_as_the_chart(org):
    result = table(org,dashboard_filter=json.dumps({'field':'nonexistent_private_field','op':'eq','value':'secret'}))
    assert result.status_code in {400,403}, result.data
