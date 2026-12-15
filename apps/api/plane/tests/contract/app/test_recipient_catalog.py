"""Recipient captions come from the field library; retiring an old input preserves work."""
import pytest
from plane.db.models import FieldDefinition, IssueAssignee, WorkflowInstance
from plane.app.services.entity_schema import field_dict
from .test_ticket_five import org, client_for
from .test_unit_manager_followup import publish
from .test_workflow_missing_inputs import setup_route

pytestmark=[pytest.mark.django_db,pytest.mark.contract]


@pytest.mark.parametrize("code",["assignee","ticket_assignees"])
def test_recipient_caption_is_the_saved_designer_title(org,code):
    field=FieldDefinition.objects.get(workspace=org["workspace"],code=code)
    client=client_for(org["admin"])
    path=f'/api/workspaces/{org["workspace"].slug}/engine/definitions/fields/{field.pk}/'
    for title in ("گیرنده","پاسخ‌گوی انتخاب‌شده"):
        result=client.patch(path,{"title":title},format="json")
        assert result.status_code==200,result.data
        field.refresh_from_db()
        assert field_dict(field)["title"]==result.data["title"]==title


def test_replacing_legacy_input_uses_existing_canonical_field_and_preserves_a_running_route(org):
    member=client_for(org["employee"]);admin=client_for(org["admin"])
    legacy=[{"field":"title","source":"name","required":True},{"field":"assignee","required":False}]
    base,root,subtype,graph,version=setup_route(org,"ticket-other",legacy,recipient="assignee")
    created=member.post(base+"engine/entities/ticket/records/",{"subtype":subtype.code,"values":{"title":"Legacy route","assignee":str(org["colleague"].pk)}},format="json")
    assert created.status_code==201,created.data
    native_ids=set(IssueAssignee.objects.filter(issue_id=created.data["id"]).values_list("pk",flat=True))
    canonical=[legacy[0],{"field":"ticket_assignees","source":"assignee_ids","required":False}]
    publish(admin,org["workspace"],subtype,{"independent":True,"sections":[{"id":"main","bindings":canonical}]})
    old=FieldDefinition.objects.get(workspace=org["workspace"],code="assignee")
    retired=admin.patch(base+f"engine/definitions/fields/{old.pk}/",{"is_active":False,"hidden_from_form":True},format="json")
    assert retired.status_code==200,retired.data
    schema=member.get(base+"engine/entities/ticket/schema/",{"record":created.data["id"]})
    assert schema.status_code==200 and "assignee" not in {field["code"] for field in schema.data["fields"]}
    detail=member.get(base+f'engine/entities/ticket/records/{created.data["id"]}/')
    assert detail.status_code==200 and detail.data["values"]["ticket_assignees"]==[str(org["colleague"].pk)]
    assert set(IssueAssignee.objects.filter(issue_id=created.data["id"]).values_list("pk",flat=True))==native_ids
    instance=WorkflowInstance.objects.get(record_id=created.data["id"])
    moved=member.post(base+f"workflows/runs/{instance.pk}/transition/",{"revision":instance.revision,"transition":"submit"},format="json")
    assert moved.status_code==200,moved.data
    instance.refresh_from_db()
    active=instance.step_runs.filter(completed_at__isnull=True).get()
    assert active.assignee_id==org["colleague"].pk and not instance.error_message
