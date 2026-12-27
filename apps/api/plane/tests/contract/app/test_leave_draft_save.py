"""Draft saves and previews must not depend on configuring a printable Word template."""
import pytest
from datetime import timedelta
from django.utils import timezone
from plane.db.models import LeaveRequest, LeaveRequestVersion, LeaveTemplateVersion, UserAbsence, WorkflowInstance
from .test_leave_requests import org, private_storage, daily, hourly, create, client_for, base, ready, sign, active_template

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("alignment", ["start", "end"])
@pytest.mark.parametrize("actor_name", ["admin", "employee"])
@pytest.mark.parametrize("body", [daily(), hourly()])
def test_draft_save_and_reload_with_logically_aligned_word_template(org, alignment, actor_name, body):
    from io import BytesIO
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from plane.app.services import leave_documents as documents
    from .test_leave_requests import upload_template

    doc = Document(BytesIO(documents.build_sample_template()))
    element = OxmlElement("w:jc")
    element.set(qn("w:val"), alignment)
    doc.paragraphs[0]._p.get_or_add_pPr().append(element)
    # Replace any earlier center setting so this is the alignment Word will read.
    properties = doc.paragraphs[0]._p.get_or_add_pPr()
    for existing in list(properties.findall(qn("w:jc")))[:-1]:
        properties.remove(existing)
    content = BytesIO()
    doc.save(content)
    workspace, actor = org["workspace"], org[actor_name]
    uploaded = upload_template(org["admin"], workspace, content.getvalue())
    assert uploaded.status_code == 201, uploaded.data
    activated = client_for(org["admin"]).post(base(workspace, f"templates/{uploaded.data['id']}/activate/"))
    assert activated.status_code == 200, activated.data
    created = create(actor, workspace, body)
    assert created.status_code == 201, created.data
    path = base(workspace, f"requests/{created.data['id']}/")
    client = client_for(actor)
    for revision in [1, 2]:
        shown = client.get(path + "preview/")
        assert shown.status_code == 200, shown.data
        assert f'text-align:{alignment}' in shown.data['html']
        assert client.get(path).data['revision'] == revision
        if revision == 1:
            saved = client.patch(path, {**body, 'reason': 'ویرایش و بازخوانی قالب', 'revision': revision}, format='json')
            assert saved.status_code == 200, saved.data


@pytest.mark.parametrize("body", [daily(), hourly()])
@pytest.mark.parametrize("actor_name", ["admin", "upper", "manager", "employee", "colleague", "hr", "other"])
def test_draft_create_edit_reload_and_preview_without_word_template(org, body, actor_name):
    workspace, actor = org["workspace"], org[actor_name]
    assert not LeaveTemplateVersion.objects.filter(workspace=workspace).exists()
    created = create(actor, workspace, body)
    assert created.status_code == 201 and created.data["status"] == "draft"
    path = base(workspace, f"requests/{created.data['id']}/")
    client = client_for(actor)
    shown = client.get(path + "preview/")
    assert shown.status_code == 200, shown.data
    assert shown.data["kind"] == "draft" and shown.data["template"] is None
    assert shown.data["fingerprint"] == "" and shown.data["signed"] is False
    assert created.data["number"] in shown.data["html"]
    assert created.data["current"]["duration_text"] in shown.data["html"]
    text = '<script>alert("test")</script>\nویرایش پیش‌نویس'
    updated = client.patch(path, {**body, "reason": text, "revision": created.data["revision"]}, format="json")
    assert updated.status_code == 200 and updated.data["revision"] == 2
    assert client.get(path).data["current"]["reason"] == text
    shown = client.get(path + "preview/")
    assert shown.status_code == 200 and "&lt;script&gt;" in shown.data["html"]
    assert "<script>" not in shown.data["html"] and "ویرایش پیش‌نویس" in shown.data["html"]
    assert client.get(base(workspace, "requests/"), {"scope": "mine"}).data["results"][0]["id"] == created.data["id"]
    assert not WorkflowInstance.objects.filter(record_id=created.data["id"]).exists()
    assert not UserAbsence.objects.filter(leave_request__id=created.data["id"]).exists()
    assert not LeaveRequestVersion.objects.get(request_id=created.data["id"]).is_locked


def test_summary_preview_cannot_bypass_signing_when_template_expires(org):
    ready(org)
    template = LeaveTemplateVersion.objects.get(workspace=org["workspace"], status="active")
    template.expires_at = timezone.localdate() - timedelta(days=1)
    template.save(update_fields=["expires_at"])
    actor, workspace = org["employee"], org["workspace"]
    created = create(actor, workspace, daily())
    assert created.status_code == 201
    shown = client_for(actor).get(base(workspace, f"requests/{created.data['id']}/preview/"))
    assert shown.status_code == 200 and shown.data["kind"] == "draft"
    refused = sign(actor, workspace, created.data["id"])
    assert refused.status_code == 400
    assert LeaveRequest.objects.get(id=created.data["id"]).status == "draft"
    assert not WorkflowInstance.objects.filter(record_id=created.data["id"]).exists()


def test_activating_a_template_restores_normal_signable_word_preview(org):
    actor, workspace = org["employee"], org["workspace"]
    created = create(actor, workspace, hourly())
    url = base(workspace, f"requests/{created.data['id']}/preview/")
    assert client_for(actor).get(url).data["kind"] == "draft"
    template = active_template(org)
    shown = client_for(actor).get(url)
    assert shown.status_code == 200 and shown.data.get("kind") != "draft"
    assert shown.data["template"]["id"] == str(template.id) and shown.data["fingerprint"]
    assert client_for(org["other"]).get(url).status_code == 403
