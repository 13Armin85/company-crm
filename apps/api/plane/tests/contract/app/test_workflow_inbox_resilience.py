"""One unavailable record must not break another person's actionable inbox."""
import pytest
from rest_framework.exceptions import NotFound
from plane.app.services import workflow_engine as engine
from .test_workflow_engine import org, submitted, _work_graph, start, ticket, act, client_for, url, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_inbox_and_error_list_work_for_every_active_member(org):
    workspace = org["workspace"]
    _, instance = submitted(org, _work_graph())
    for who in ("admin", "employee", "colleague", "manager", "upper", "top"):
        client = client_for(org[who])
        inbox = client.get(url(workspace, "inbox/"))
        assert inbox.status_code == 200, (who, inbox.data)
        assert all(row["instance_id"] == str(instance.id) for row in inbox.data["steps"])
        assert bool(inbox.data["steps"]) is (who == "employee")
        errors = client.get(url(workspace, "runs/"), {"status": "error"})
        allowed = engine.can_view_error_instances(org[who], workspace)
        assert inbox.data['can_view_errors'] is allowed
        assert errors.status_code == (200 if allowed else 403), (who, errors.data)
        if allowed:
            assert errors.data["results"] == []


def test_view_all_grant_alone_does_not_expose_error_list(org):
    grant(org['employee'], 'Workflow.ViewAll')
    assert not engine.can_view_error_instances(org['employee'], org['workspace'])
    response = client_for(org['employee']).get(url(org['workspace'], 'runs/'), {'status':'error'})
    assert response.status_code == 403


def test_normal_user_cannot_discover_error_records_through_unfiltered_list(org):
    _, instance = submitted(org, _work_graph())
    instance.status = 'error'
    instance.error_message = 'Private management error'
    instance.save()
    grant(org['employee'], 'Workflow.ViewAll')
    response = client_for(org['employee']).get(url(org['workspace'], 'runs/'))
    assert response.status_code == 200
    assert response.data['results'] == []


def test_inactive_unit_does_not_make_its_manager_an_error_reviewer(org):
    assert engine.can_view_error_instances(org['manager'], org['workspace'])
    org['team'].is_active = False
    org['team'].save()
    assert not engine.can_view_error_instances(org['manager'], org['workspace'])


def test_missing_record_does_not_remove_other_actions_or_break_error_list(org, monkeypatch):
    workspace, employee = org["workspace"], org["employee"]
    _, valid = submitted(org, _work_graph())
    other = ticket(workspace, employee, name="Unavailable source")
    broken = start(workspace, other, employee)
    assert act(employee, broken, "transition", workspace, transition="submit").status_code == 200
    original = engine.record_parts
    def parts(entity, identifier):
        if identifier == other.id:
            raise NotFound("Source deleted")
        return original(entity, identifier)
    monkeypatch.setattr(engine, "record_parts", parts)
    inbox = client_for(employee).get(url(workspace, "inbox/"))
    assert inbox.status_code == 200, inbox.data
    assert [row["instance_id"] for row in inbox.data["steps"]] == [str(valid.id)]
    broken.status = "error"
    broken.error_message = "An assignment needs correction"
    broken.save()
    grant(org["manager"], "Workflow.ViewAll")
    errors = client_for(org["manager"]).get(url(workspace, "runs/"), {"status": "error"})
    assert errors.status_code == 200, errors.data
    assert errors.data["results"][0]["record_available"] is False
    assert errors.data["results"][0]["error_message"] == broken.error_message


def test_source_without_native_or_sidecar_is_not_an_actionable_item(org, monkeypatch):
    _, instance = submitted(org, _work_graph())
    monkeypatch.setattr(engine, "record_parts", lambda *_: (None, None))
    inbox = engine.inbox(org["employee"], org["workspace"])
    assert inbox["steps"] == []
