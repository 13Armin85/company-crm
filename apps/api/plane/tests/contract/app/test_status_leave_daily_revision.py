from datetime import timedelta
from io import BytesIO

import pytest
from docx import Document

from plane.app.services import daily_report_draft, leave_documents, leave_requests
from plane.db.models import LeaveRequestVersion
from .test_ticket_eight import D, at, frozen, org, ticket, ws, put_day
from .test_shared_work_calendar import shared
from .test_leave_requests import org as leave_org, ready, give_signature, submitted, wf_act, base, client_for, png

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_historical_draft_uses_status_and_timer_at_end_of_selected_day(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        issue = ticket(shared, user, status="in_progress")
    with frozen(at(D + timedelta(days=1), 12)):
        issue.status = "done"
        issue.save()
    now = at(D + timedelta(days=2), 11)
    yesterday = daily_report_draft.suggestions(workspace, user, D, now=now)
    work = next(row for row in yesterday if row["source_kind"] == "issue")
    assert work["kind"] == "in_progress" and work["worked_seconds"] == 510 * 60
    next_day = daily_report_draft.suggestions(workspace, user, D + timedelta(days=1), now=now)
    work = next(row for row in next_day if row["source_kind"] == "issue")
    assert work["kind"] == "done" and work["worked_seconds"] == 270 * 60
    assert not daily_report_draft.suggestions(workspace, user, D + timedelta(days=2), now=now)


def test_creation_suggestion_has_no_time_and_old_idle_assignment_is_not_work(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D - timedelta(days=20), 8)):
        old = ticket(shared, user, status="todo")
    with frozen(at(D, 9)):
        created = ticket(shared, user, status="todo")
    rows = daily_report_draft.suggestions(workspace, user, D, now=at(D + timedelta(days=1), 11), include_unmeasured=True)
    assert len(rows) == 1 and rows[0]["source_id"] == str(created.id) and rows[0]["kind"] == "created"
    assert rows[0]["worked_seconds"] is None
    saved = put_day(shared, user, now=at(D + timedelta(days=1), 11), items=[{
        "kind": "created", "text": rows[0]["text"], "issue_id": str(created.id), "source_kind": "creation", "source_id": str(created.id),
        "start_time": "08:00", "end_time": "16:00", "worked_seconds": 9999,
    }])
    assert saved.status_code == 200, saved.data
    item = saved.data["report"]["items"][0]
    assert item["kind"] == "created" and item["worked_seconds"] is None and item["start_time"] is None and item["end_time"] is None
    rejected = put_day(shared, user, revision=1, now=at(D + timedelta(days=1), 11), items=[{"kind": "created", "text": "قدیمی", "issue_id": str(old.id)}])
    assert rejected.status_code == 400


def test_status_change_on_someone_elses_ticket_is_not_personal_work(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D - timedelta(days=1), 8)):
        issue = ticket(shared, shared["outsider"], creator=shared["outsider"], status="todo")
    with frozen(at(D, 10)):
        issue.status = "done"
        issue.save(created_by_id=user.id)
    assert not daily_report_draft.suggestions(workspace, user, D, now=at(D + timedelta(days=1), 11))


def test_manager_explicitly_signs_print_and_original_requester_document_is_preserved(leave_org):
    org = leave_org
    ready(org)
    row = submitted(org)
    manager, workspace = org["manager"], org["workspace"]
    version = LeaveRequestVersion.objects.get(request_id=row["id"])
    original_id, original_hash = version.document_id, version.document_sha256
    assert wf_act(manager, workspace, row["id"], "approve").status_code == 400
    assert wf_act(manager, workspace, row["id"], "approve", confirm_signature=True).status_code == 400
    image = give_signature(org, manager, image=png(b"\xff\x00\x00"))
    approved = wf_act(manager, workspace, row["id"], "approve", confirm_signature=True)
    assert approved.status_code == 200, approved.data
    version.refresh_from_db()
    assert version.manager_signed_by_id == manager.id and version.manager_signature_id == image.id
    assert version.document_id == original_id and version.document_sha256 == original_hash
    assert version.approved_document_id and version.manager_signed_at
    preview = client_for(org["employee"]).get(base(workspace, f"requests/{row['id']}/preview/"))
    assert preview.status_code == 200 and manager.display_name in preview.data["html"]
    assert preview.data["html"].count("data:image/") >= 2
    assert len(Document(BytesIO(leave_requests._document_bytes(version))).inline_shapes) >= 2


def test_print_template_fields_are_optional_and_both_signatures_are_catalogued():
    document = Document()
    document.add_paragraph("قالب دلخواه بدون فیلد")
    stream = BytesIO()
    document.save(stream)
    assert leave_documents.validate_template(stream.getvalue())["issues"] == []
    assert all(not field["required"] for field in leave_documents.catalog())
    assert {"signature", "manager_signature", "manager_name", "manager_signed_at"} <= {field["key"] for field in leave_documents.catalog()}
