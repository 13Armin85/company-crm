import pytest
from plane.app.services import workflow_engine as engine
from plane.app.services.workflow_history import enrich_history, display_value
from .test_workflow_engine import org, submitted, approval_graph, act, run_of

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_history_has_real_destination_holder_and_versioned_step_titles(org):
    _, instance = submitted(org, approval_graph())
    rows = engine.timeline(instance)
    assert len({row['id'] for row in rows}) == len(rows)
    submit = next(row for row in rows if row['transition'] == 'submit')
    assert submit['from_title'] == 'ثبت درخواست'
    assert submit['to_title'] == 'تأیید مدیر مستقیم'
    assert submit['assignment']['people'][0]['id'] == str(org['manager'].id)
    assert submit['assignment']['at_text']
    assert submit['holder'][0]['id'] == str(org['employee'].id)
    assert len(enrich_history(instance, [rows[0], rows[0]])) == 1


def test_repeated_returns_are_kept_as_distinct_real_decisions(org):
    _, instance = submitted(org, approval_graph())
    for _ in range(2):
        assert act(org['manager'], instance, 'transition', org['workspace'], transition='return', reason='اصلاح').status_code == 200
        assert act(org['employee'], instance, 'transition', org['workspace'], transition='submit').status_code == 200
    rows = engine.timeline(instance)
    assert len([row for row in rows if row['kind'] == 'return']) == 2
    assert len([row for row in rows if row['transition'] == 'submit']) == 3


def test_next_steps_follow_graph_edges_not_visual_order_or_actor_action_grants(org):
    _, instance = submitted(org, approval_graph())
    payload = engine.instance_payload(instance, org['employee'])
    assert payload['actions']['transitions'] == []
    assert {row['title'] for row in payload['next_steps']} >= {'ثبت درخواست', 'تأیید مدیر بالادست', 'رد شد'}
    assert 'پایان' not in {row['title'] for row in payload['next_steps']}


def test_change_values_are_readable_without_internal_identifiers():
    assert display_value(None, {}) == 'ثبت نشده'
    assert display_value(True, {}) == 'بله'
    assert display_value('in_progress', {'in_progress':'در حال انجام'}) == 'در حال انجام'
    assert display_value('f273bd75-df95-4f4f-878d-f90382b16000', {}) == 'گزینهٔ ثبت‌شده'
    assert display_value(12, {}) == '۱۲'
