from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.test import override_settings
from django.utils import timezone

from plane.app.services import assistant
from plane.app.services.work_calendar import local_today
from plane.db.models import EntityEvent, EntityType, Issue, Project, State

from .test_ticket_five import client_for, grant, org, ticket

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def enable_assistant():
    with override_settings(CRM_ASSISTANT_ENABLED=True):
        yield


def ask(org, actor, text):
    return assistant.answer(org["workspace"], SimpleNamespace(user=actor), question=text)


def completed(org, project, completed_by, *, days_ago=1, priority="urgent", status="done"):
    record = ticket(org, org["colleague"], creator=org["outsider"], priority=priority, status=status)
    moment = timezone.now() - timedelta(days=days_ago)
    Issue.objects.filter(pk=record.pk).update(completed_at=moment)
    if project:
        group = "cancelled" if status == "duplicate" else "completed"
        state, _ = State.objects.get_or_create(
            workspace=org["workspace"], project=project, name=status, group=group,
        )
        Issue.objects.filter(pk=record.pk).update(project=project, state=state)
    if completed_by:
        event = EntityEvent(
            workspace=org["workspace"], entity=EntityType.objects.get(workspace=org["workspace"], code="ticket"),
            record_id=record.pk, event_type="ticket.category_changed", metadata={"category_after": "done"},
        )
        event.save(created_by_id=completed_by.pk)
        EntityEvent.objects.filter(pk=event.pk).update(created_at=moment + timedelta(seconds=1))
    return record


def test_plain_persian_composes_rank_period_project_priority_direction_and_limit(org):
    workspace = org["workspace"]
    project = Project.objects.create(workspace=workspace, name="شهرسازی", identifier="URB")
    other_project = Project.objects.create(workspace=workspace, name="مالی", identifier="FIN")
    employee, manager = org["employee"], org["manager"]
    for _ in range(2):
        completed(org, project, employee)
    completed(org, project, manager)
    completed(org, project, manager, days_ago=20)
    completed(org, project, manager, priority="low")
    completed(org, project, manager, status="duplicate")
    completed(org, other_project, manager)
    completed(org, project, None)

    answer = ask(org, org["admin"], "افرادی که بیشترین کارهای فوری رو در پروژه شهرسازی در ۷ روز اخیر انجام دادن رتبه بندی کن")
    assert answer["status"] == "ok", answer
    assert [row["cells"] for row in answer["table"]["rows"]] == [[1, "employee", 2], [2, "manager", 1]]
    assert answer["range"]["to_text"]
    spec = assistant.read_context(answer["context"], workspace, org["admin"])
    assert (spec.measure, spec.priority, spec.period) == ("completed", "urgent", "7 روز اخیر")

    bottom = ask(org, org["admin"], "۱ نفر با کمترین تعداد کار فوری انجام شده پروژه «شهرسازی» در ۷ روز اخیر")
    assert [row["cells"] for row in bottom["table"]["rows"]] == [[1, "manager", 1]]
    oldest = ask(org, org["admin"], f"رتبه بندی افراد برای کارهای انجام شده در {local_today(workspace).isoformat()}")
    assert oldest["status"] == "no_data"


def test_nonadmin_cannot_rank_other_people_even_with_workspace_report_grants(org):
    viewer = org["manager"]
    grant(viewer, "Issue.ViewAll", "Issue.ViewUnprojected", "Report.ViewAll", "Report.Export")
    response = ask(org, viewer, "افرادی که بیشترین کار ها رو انجام دادن رتبه بندی کن")
    assert response["status"] == "forbidden"
    assert "table" not in response
    own = ticket(org, viewer, name="کار مرتبط", creator=viewer, priority="urgent")
    ticket(org, org["employee"], creator=org["employee"], priority="low")
    result = ask(org, viewer, "اولویت های کارهای من را از زیاد به کم رتبه بندی کن")
    assert result["status"] == "ok", result
    assert [row["cells"] for row in result["table"]["rows"]] == [[1, "فوری", 1]]
    assert str(own.pk) not in str(result["table"])


def test_rank_uses_created_by_for_registration_and_signed_query_for_export(org):
    workspace, admin = org["workspace"], org["admin"]
    for _ in range(2):
        ticket(org, org["manager"], creator=org["employee"])
    ticket(org, org["employee"], creator=org["manager"])
    answer = ask(org, admin, "چه کسانی بیشترین تیکت رو این هفته ثبت کردن")
    assert answer["status"] == "ok", answer
    assert [row["cells"] for row in answer["table"]["rows"]] == [[1, "employee", 2], [2, "manager", 1]]
    client = client_for(admin)
    result = client.post(
        f"/api/workspaces/{workspace.slug}/assistant/export/",
        {"context": answer["context"], "format": "csv"},
        format="json",
    )
    assert result.status_code == 200
    content = b"".join(result.streaming_content).decode("utf-8-sig")
    assert "1,employee,2" in content and "2,manager,1" in content
