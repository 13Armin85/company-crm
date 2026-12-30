"""Internal correspondence: explicit signing, version receipt and server-side bypass checks."""

from types import SimpleNamespace

import pytest
from django.urls import resolve
from rest_framework.test import APIClient

from plane.app.services import correspondence
from plane.db.models import (
    EntityEvent,
    EntityRecord,
    EntityType,
    FieldDefinition,
    LookupCategory,
    LookupValue,
    LeaveRequest,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
    User,
    WorkspaceMember,
    Notification,
    UserNotificationPreference,
    OrganizationRole,
    OrganizationUnit,
    OrganizationUnitMember,
    UserOrganizationRole,
)
from plane.tests.contract.app.test_entity_engine import engine, make_entity
from plane.app.services.entity_schema import schema_fields
from plane.app.services.entity_records import default_value, get_record

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def prepared(engine, monkeypatch):
    workspace, actor, client = engine
    states = LookupCategory.objects.create(workspace=workspace, code="internal-states", title="وضعیت مکاتبه")
    for code in ("draft", "review", "done", "cancelled"):
        LookupValue.objects.create(category=states, code=code, title=code)
    entity, form = make_entity(
        engine,
        [{"code": "internal_state", "title": "وضعیت", "kind": "select", "lookup": states,
          "config": {"lookup_codes": True}}],
        code="internal-case",
    )
    entity.view_settings = {"navigation_category": "correspondence", "internal_correspondence": True}
    entity.save(update_fields=["view_settings"])
    graph = {
        "steps": [
            {"code": "draft", "title": "ثبت", "type": "start", "status_code": "draft", "assignee": {"type": "subject"}},
            {"code": "review", "title": "بررسی", "type": "approval", "status_code": "review",
             "assignee": {"type": "user", "user_id": str(actor.id)}},
            {"code": "done", "title": "پایان", "type": "end", "status_code": "done", "assignee": {"type": "none"}},
        ],
        "transitions": [
            {"code": "submit", "from": "draft", "to": "review", "kind": "advance", "label": "ارسال"},
            {"code": "approve", "from": "review", "to": "done", "kind": "approve", "label": "تأیید"},
        ],
    }
    definition = WorkflowDefinition.objects.create(
        workspace=workspace, entity=entity, title="مکاتبه", settings={"status_field": "internal_state"}
    )
    version = WorkflowVersion.objects.create(definition=definition, number=1, status="published", graph=graph)
    row = EntityRecord.objects.create(
        workspace=workspace, entity=entity, number="M-1",
        data={"title": "<script>نمونه</script>", "internal_state": "draft"},
        form_version=form.published, workflow_version=version, created_by_id=actor.id,
    )
    EntityRecord.objects.filter(id=row.id).update(created_by=actor)
    row.refresh_from_db()
    monkeypatch.setattr(
        correspondence.signatures, "current",
        lambda *_: SimpleNamespace(
            id=actor.id, user_id=actor.id, has_consent=True,
            _meta=SimpleNamespace(model_name="signatureimage"),
        ),
    )
    base = f"/api/workspaces/{workspace.slug}/correspondence/{entity.code}/records/{row.id}/"
    return workspace, actor, client, entity, row, base


def test_send_and_approve_require_explicit_signature_and_print_escapes_data(engine, monkeypatch):
    workspace, actor, client, entity, row, base = prepared(engine, monkeypatch)
    assert row.created_by_id == actor.id
    assert EntityRecord.objects.filter(entity=entity, workspace=workspace, created_by=actor, id=row.id).exists()
    direct_start = client.post(
        f"/api/workspaces/{workspace.slug}/workflows/records/{entity.code}/{row.id}/", {}, format="json"
    )
    assert direct_start.status_code == 400
    assert get_record(entity, actor, row.id)[0].id == row.id
    assert resolve(base).func.view_class.__name__ == "CorrespondenceRecordEndpoint"
    visible = client.get(base)
    assert visible.status_code == 200, visible.data
    assert [choice["code"] for choice in visible.data["start_transitions"]] == ["submit"]
    sent = client.post(f"{base}send/", {"revision": row.revision}, format="json")
    assert sent.status_code == 200, sent.data
    instance = WorkflowInstance.objects.get(id=sent.data["workflow_id"])
    assert instance.current_step == "review"
    assert client.get(base).data["can_resubmit"] is False
    row.refresh_from_db()
    assert client.post(
        f"{base}send/",
        {"revision": row.revision, "workflow_revision": instance.revision, "transition": "approve"},
        format="json",
    ).status_code == 400
    direct_approval = client.post(
        f"/api/workspaces/{workspace.slug}/workflows/runs/{instance.id}/transition/",
        {"transition": "approve", "revision": instance.revision}, format="json",
    )
    assert direct_approval.status_code == 400
    approved = client.post(
        f"{base}approve/",
        {"revision": row.revision, "workflow_revision": instance.revision, "transition": "approve"},
        format="json",
    )
    assert approved.status_code == 200, approved.data
    assert client.get(base).data["start_transitions"] == []
    assert client.post(f"{base}send/", {"revision": row.revision}, format="json").status_code == 400
    receipts = list(EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.signed"))
    assert len(receipts) == 2
    assert EntityEvent.objects.filter(workspace=workspace, event_type="signature.used", metadata__subject_user=str(actor.id)).count() == 2
    assert receipts[0].metadata["form_version"] == str(row.form_version_id)
    assert receipts[0].metadata["workflow_version"] == str(instance.version_id)
    printed = client.get(f"{base}print/")
    assert printed.status_code == 200
    assert b"<script>" not in printed.content
    assert "&lt;script&gt;" in printed.content.decode("utf-8")
    assert EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.printed").exists()


def test_multiple_start_routes_are_shown_and_the_selected_route_is_signed(engine, monkeypatch):
    _, _, client, _, row, base = prepared(engine, monkeypatch)
    version = row.workflow_version
    graph = version.graph
    graph["transitions"].append({
        "code": "alternate-submit", "from": "draft", "to": "review", "kind": "advance", "label": "ارسال جایگزین",
    })
    version.graph = graph
    version.save(update_fields=["graph"])
    detail = client.get(base)
    assert detail.status_code == 200
    assert {choice["code"] for choice in detail.data["start_transitions"]} == {"submit", "alternate-submit"}
    ambiguous = client.post(f"{base}send/", {"revision": row.revision}, format="json")
    assert ambiguous.status_code == 400
    selected = client.post(
        f"{base}send/", {"revision": row.revision, "transition": "alternate-submit"}, format="json",
    )
    assert selected.status_code == 200, selected.data


def test_return_for_correction_requires_new_revision_and_a_new_signature(engine, monkeypatch):
    workspace, _, client, entity, row, base = prepared(engine, monkeypatch)
    version = row.workflow_version
    graph = version.graph
    graph["transitions"].append({
        "code": "return-for-correction", "from": "review", "to": "draft", "kind": "return",
        "label": "بازگشت برای اصلاح",
    })
    version.graph = graph
    version.save(update_fields=["graph"])
    sent = client.post(f"{base}send/", {"revision": row.revision}, format="json")
    assert sent.status_code == 200, sent.data
    instance = WorkflowInstance.objects.get(id=sent.data["workflow_id"])
    returned = client.post(
        f"/api/workspaces/{workspace.slug}/workflows/runs/{instance.id}/transition/",
        {"revision": instance.revision, "transition": "return-for-correction", "reason": "اطلاعات را اصلاح کنید"},
        format="json",
    )
    assert returned.status_code == 200, returned.data
    detail = client.get(base)
    assert detail.status_code == 200 and detail.data["can_resubmit"] is True
    row.refresh_from_db()
    edited = client.patch(
        f"/api/workspaces/{workspace.slug}/engine/entities/{entity.code}/records/{row.id}/",
        {"revision": row.revision, "values": {"title": "درخواست اصلاح‌شده"}}, format="json",
    )
    assert edited.status_code == 200, edited.data
    instance.refresh_from_db()
    resent = client.post(
        f"{base}send/",
        {"revision": edited.data["revision"], "workflow_revision": instance.revision, "transition": "submit"},
        format="json",
    )
    assert resent.status_code == 200, resent.data
    assert EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.signed").count() == 2


def test_unsigned_draft_cannot_start_a_workflow_implicitly(engine, monkeypatch):
    workspace, actor, client, entity, row, base = prepared(engine, monkeypatch)
    response = client.post(
        f"/api/workspaces/{workspace.slug}/engine/entities/{entity.code}/records/",
        {"values": {"title": "پیش‌نویس", "internal_state": "draft"}}, format="json",
    )
    assert response.status_code == 201, response.data
    assert not WorkflowInstance.objects.filter(entity=entity, record_id=response.data["id"]).exists()
    assert not EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.signed").exists()


def test_published_correspondence_form_keeps_its_field_definition(engine, monkeypatch):
    workspace, actor, client, entity, row, _ = prepared(engine, monkeypatch)
    form = row.form_version.layout
    response = client.post(
        f"/api/workspaces/{workspace.slug}/engine/forms/{entity.code}/",
        {"revision": form.revision, "change_note": "نسخهٔ درخواست"}, format="json",
    )
    assert response.status_code == 200, response.data
    form.refresh_from_db()
    assert form.published.schema["_field_snapshot"]["internal_state"]["title"] == "وضعیت"
    FieldDefinition.objects.filter(workspace=workspace, code="internal_state").update(title="عنوان جدید")
    _, fields = schema_fields(entity, version=form.published)
    assert fields["internal_state"]["title"] == "وضعیت"


def test_missing_signature_does_not_start_or_sign_request(engine, monkeypatch):
    workspace, actor, client, entity, row, base = prepared(engine, monkeypatch)
    monkeypatch.setattr(correspondence.signatures, "current", lambda *_: None)
    response = client.post(f"{base}send/", {"revision": row.revision}, format="json")
    assert response.status_code == 400
    assert not WorkflowInstance.objects.filter(entity=entity, record_id=row.id).exists()
    assert not EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.signed").exists()


def test_new_request_pins_workflow_version_and_other_member_cannot_print(engine, monkeypatch):
    workspace, actor, client, entity, _, _ = prepared(engine, monkeypatch)
    created = client.post(
        f"/api/workspaces/{workspace.slug}/engine/entities/{entity.code}/records/",
        {"values": {"title": "درخواست قدیمی", "internal_state": "draft"}}, format="json",
    )
    assert created.status_code == 201, created.data
    row = EntityRecord.objects.get(id=created.data["id"])
    old_version = row.workflow_version
    assert old_version is not None
    old_version.status = "retired"
    old_version.save(update_fields=["status"])
    newer = WorkflowVersion.objects.create(
        definition=old_version.definition, number=2, status="published", graph=old_version.graph,
    )
    outsider = User.objects.create_user(
        email="private-reader@example.test", username="private-reader", password="SafePassword!2026",
    )
    WorkspaceMember.objects.create(workspace=workspace, member=outsider, role=15)
    other = APIClient()
    other.force_authenticate(outsider)
    path = f"/api/workspaces/{workspace.slug}/correspondence/{entity.code}/records/{row.id}/"
    assert other.get(path).status_code in {403, 404}
    assert other.get(f"{path}print/").status_code in {403, 404}
    sent = client.post(f"{path}send/", {"revision": row.revision}, format="json")
    assert sent.status_code == 200, sent.data
    assert WorkflowInstance.objects.get(id=sent.data["workflow_id"]).version_id == old_version.id
    assert newer.id != old_version.id


def test_correspondence_action_respects_the_receivers_personal_preference(engine, monkeypatch):
    workspace, actor, client, entity, row, base = prepared(engine, monkeypatch)
    approver = User.objects.create_user(
        email="approver@example.test", username="approver", password="SafePassword!2026",
    )
    WorkspaceMember.objects.create(workspace=workspace, member=approver, role=15)
    version = row.workflow_version
    graph = version.graph
    graph["steps"][1]["assignee"]["user_id"] = str(approver.id)
    version.graph = graph
    version.save(update_fields=["graph"])
    UserNotificationPreference.objects.create(user=approver, crm_correspondence_action=False)
    sent = client.post(f"{base}send/", {"revision": row.revision}, format="json")
    assert sent.status_code == 200, sent.data
    assert not Notification.objects.filter(receiver=approver, sender="crm:correspondence:action").exists()
    UserNotificationPreference.objects.filter(user=approver).update(crm_correspondence_action=True)
    created = client.post(
        f"/api/workspaces/{workspace.slug}/engine/entities/{entity.code}/records/",
        {"values": {"title": "درخواست دوم", "internal_state": "draft"}}, format="json",
    )
    assert created.status_code == 201, created.data
    path = f"/api/workspaces/{workspace.slug}/correspondence/{entity.code}/records/{created.data['id']}/"
    sent_again = client.post(f"{path}send/", {"revision": created.data["revision"]}, format="json")
    assert sent_again.status_code == 200, sent_again.data
    assert Notification.objects.filter(receiver=approver, sender="crm:correspondence:action").count() == 1


def test_profile_defaults_use_the_requesters_current_workspace_profile(engine):
    workspace, _, _ = engine
    actor = User.objects.create_user(
        email="profile-default@example.test", username="profile-default", password="SafePassword!2026",
    )
    actor.display_name = "کارمند نمونه"
    actor.save(update_fields=["display_name"])
    WorkspaceMember.objects.create(workspace=workspace, member=actor, role=15)
    unit = OrganizationUnit.objects.create(workspace=workspace, title="پشتیبانی")
    OrganizationUnitMember.objects.create(unit=unit, user=actor)
    role = OrganizationRole.objects.create(workspace=workspace, name="کارشناس")
    UserOrganizationRole.objects.create(workspace=workspace, user=actor, role=role)
    actor._engine_workspace = workspace
    for source, expected in (
        ("profile_name", "کارمند نمونه"),
        ("profile_unit", "پشتیبانی"),
        ("profile_role", "کارشناس"),
    ):
        assert default_value({"kind": "short_text", "config": {"default_dynamic": source}}, actor) == expected


def test_requester_can_withdraw_only_in_configured_step_and_signature_receipt_remains(engine, monkeypatch):
    workspace, actor, client, entity, row, base = prepared(engine, monkeypatch)
    definition = row.workflow_version.definition
    definition.settings = {**definition.settings, "withdraw_steps": ["review"], "cancel_status": "cancelled"}
    definition.save(update_fields=["settings"])
    sent = client.post(f"{base}send/", {"revision": row.revision}, format="json")
    assert sent.status_code == 200, sent.data
    instance = WorkflowInstance.objects.get(id=sent.data["workflow_id"])
    response = client.post(
        f"/api/workspaces/{workspace.slug}/workflows/runs/{instance.id}/cancel/",
        {"revision": instance.revision, "reason": "درخواست دیگر لازم نیست"}, format="json",
    )
    assert response.status_code == 200, response.data
    instance.refresh_from_db()
    row.refresh_from_db()
    assert instance.status == "cancelled"
    assert row.data["internal_state"] == "cancelled"
    assert EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.signed").count() == 1


def test_manager_can_order_correspondence_types(engine, monkeypatch):
    workspace, _, client, entity, _, _ = prepared(engine, monkeypatch)
    response = client.patch(
        f"/api/workspaces/{workspace.slug}/engine/definitions/entities/{entity.id}/",
        {"navigation_order": 7}, format="json",
    )
    assert response.status_code == 200, response.data
    entity.refresh_from_db()
    assert entity.view_settings["navigation_order"] == 7
    assert response.data["navigation_order"] == 7


def test_correspondence_type_cannot_leave_its_category_after_requests_exist(engine, monkeypatch):
    workspace, _, client, entity, _, _ = prepared(engine, monkeypatch)
    response = client.patch(
        f"/api/workspaces/{workspace.slug}/engine/definitions/entities/{entity.id}/",
        {"navigation_category": "data"}, format="json",
    )
    assert response.status_code == 400
    entity.refresh_from_db()
    assert entity.view_settings["internal_correspondence"] is True


def test_deactivated_type_keeps_existing_requests_readable_and_printable(engine, monkeypatch):
    workspace, _, client, entity, row, base = prepared(engine, monkeypatch)
    entity.is_active = False
    entity.save(update_fields=["is_active"])
    assert client.get(base).status_code == 200
    assert client.get(f"{base}print/").status_code == 200
    edited = client.patch(
        f"/api/workspaces/{workspace.slug}/engine/entities/{entity.code}/records/{row.id}/",
        {"revision": row.revision, "values": {"title": "درخواست قبلی"}}, format="json",
    )
    assert edited.status_code == 200, edited.data


def test_correspondence_menu_lists_drafts_and_signed_requests_separately(engine, monkeypatch):
    workspace, _, client, _, row, base = prepared(engine, monkeypatch)
    list_path = f"/api/workspaces/{workspace.slug}/correspondence/requests/"
    drafts = client.get(list_path, {"scope": "drafts"})
    assert drafts.status_code == 200, drafts.data
    assert [item["id"] for item in drafts.data["results"]] == [str(row.id)]
    sent = client.post(f"{base}send/", {"revision": row.revision}, format="json")
    assert sent.status_code == 200, sent.data
    assert client.get(list_path, {"scope": "drafts"}).data["count"] == 0
    mine = client.get(list_path, {"scope": "mine"})
    assert mine.status_code == 200 and mine.data["results"][0]["signed"] is True


def test_correspondence_lists_include_existing_leave_requests(engine, monkeypatch):
    workspace, actor, client, _, _, _ = prepared(engine, monkeypatch)
    draft = LeaveRequest.objects.create(workspace=workspace, requester=actor, number="L-1", status="draft")
    approved = LeaveRequest.objects.create(workspace=workspace, requester=actor, number="L-2", status="approved")
    base = f"/api/workspaces/{workspace.slug}/correspondence/requests/"
    drafts = client.get(base, {"scope": "drafts"})
    assert drafts.status_code == 200
    assert f"/leave-requests/{draft.id}" in [item["path"] for item in drafts.data["results"]]
    history = client.get(base, {"scope": "history"})
    assert history.status_code == 200
    assert f"/leave-requests/{approved.id}" in [item["path"] for item in history.data["results"]]


def test_manager_can_create_a_new_correspondence_type_without_hardcoding_it(engine):
    workspace, _, client = engine
    created = client.post(
        f"/api/workspaces/{workspace.slug}/engine/definitions/entities/",
        {
            "code": "mission-request", "title": "مأموریت", "description": "درخواست مأموریت",
            "navigation_category": "correspondence", "navigation_order": 4,
        }, format="json",
    )
    assert created.status_code == 201, created.data
    entity = EntityType.objects.get(id=created.data["id"])
    assert entity.view_settings["internal_correspondence"] is True
    assert entity.view_settings["navigation_order"] == 4


def test_native_ticket_cannot_be_misclassified_as_internal_correspondence(engine):
    workspace, _, client = engine
    ticket = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    changed = client.patch(
        f"/api/workspaces/{workspace.slug}/engine/definitions/entities/{ticket.id}/",
        {"navigation_category": "correspondence"}, format="json",
    )
    assert changed.status_code == 400
    ticket.refresh_from_db()
    assert ticket.view_settings.get("internal_correspondence") is not True


def test_correspondence_types_and_cash_template(engine):
    from plane.app.services import correspondence_types as types, workflow_engine, workflow_actions

    workspace, actor, client = engine
    entity = types.new_type(workspace, actor, {"code": "petty-cash", "title": "تنخواه", "source": "petty-cash"})
    version = types.current(entity)
    assert version and version.status == "draft"
    assert not workflow_engine.validate_graph(version.definition, version.graph)
    workflow_actions.publish(workspace, actor, version.id, {})
    types.configure(entity, actor, {"code": entity.code, "state": "active"})
    assert types.describe(entity, True)["ready"]
    assert types.describe(entity, True)["attachment_required"]


def test_mission_documents_and_attachment_gate(engine, monkeypatch, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.test import override_settings
    from plane.app.services import correspondence_documents as docs, entity_records
    from plane.tests.contract.app.test_leave_requests import png

    workspace, actor, client = engine
    root = f"/api/workspaces/{workspace.slug}/correspondence/"
    admin = root + "types/"

    def action(kind, **values):
        result = client.post(admin, {"action": kind, "code": "mission", **values}, format="json")
        assert result.status_code in (200, 201), result.data
        return result.data

    from django.core.files.storage import FileSystemStorage

    monkeypatch.setattr(docs.FileAsset._meta.get_field("asset"), "storage", FileSystemStorage(location=tmp_path))
    with override_settings(MEDIA_ROOT=tmp_path):
        new = action("create", title="مأموریت")
        assert not new["ready"]
        entity = EntityType.objects.get(workspace=workspace, code="mission")
        from plane.app.services import correspondence_types as types

        draft = types.current(entity)
        draft.graph["steps"][1]["assignee"] = {"type": "user", "user_id": str(actor.id)}
        draft.save()
        action("publish")
        sample = client.get(admin + "mission/template/")
        assert sample.status_code == 200
        data = b"".join(sample.streaming_content)
        up = client.post(admin, {"code": "mission", "action": "upload", "title": "ماموریت",
                                 "file": SimpleUploadedFile("mission.docx", data)}, format="multipart")
        assert up.status_code == 200, up.data
        action("activate", template=up.data["templates"][0]["id"])
        action("configure", state="active", attachment_required=True)
        entity.refresh_from_db()
        values = {"title": "سفر", "letter_description": "بازدید از شعبه"}
        saved = entity_records.save_record(entity, actor, {"values": values})
        EntityRecord.objects.filter(id=saved["id"]).update(created_by=actor)
        row = EntityRecord.objects.get(id=saved["id"])
        base = f"{root}mission/records/{row.id}/"
        detail = client.get(base)
        assert detail.status_code == 200, detail.data
        def submit():
            return client.post(base + "send/", {"revision": row.revision}, format="json")
        assert submit().status_code == 400
        assert client.post(base + "files/", {"file": SimpleUploadedFile("x.pdf", b"fake")}).status_code == 400
        attached = client.post(base + "files/", {"file": SimpleUploadedFile("x.png", png())})
        assert attached.status_code == 201, attached.data
        file_url = base + "files/" + attached.data["id"] + "/"
        assert client.get(file_url).status_code == 200
        image = SimpleNamespace(pk=actor.id, id=actor.id, user_id=actor.id, has_consent=True)
        monkeypatch.setattr(correspondence.signatures, "current", lambda *_: image)
        monkeypatch.setattr(docs.SignatureImage.objects, "get", lambda **_: image)
        monkeypatch.setattr(correspondence.signatures, "image_bytes", lambda *_: png())
        monkeypatch.setattr(correspondence.signatures, "audit", lambda *args, **kwargs: None)
        response = submit()
        assert response.status_code == 200, response.data
        assert client.delete(file_url).status_code == 403
        row.refresh_from_db()
        instance = WorkflowInstance.objects.get(pk=response.data["workflow_id"])
        result = client.post(base + "approve/", {"revision": row.revision, "workflow_revision": instance.revision,
                                                "transition": "manager_ok"}, format="json")
        assert result.status_code == 200, result.data
        assert client.get(base + "print/").status_code == 200
        assert client.get(base + "files/?word=1").status_code == 200


@pytest.mark.parametrize("amount, target", [(100000000, "done"), (100000001, "finance")])
def test_cash_routing_and_payment_actions(engine, amount, target, monkeypatch, tmp_path):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.files.storage import FileSystemStorage
    from plane.app.services import correspondence_documents as docs, correspondence_types as types, workflow_actions, entity_records
    from plane.tests.contract.app.test_leave_requests import png

    monkeypatch.setattr(docs.FileAsset._meta.get_field("asset"), "storage", FileSystemStorage(location=tmp_path))
    workspace, actor, client = engine
    entity = types.new_type(workspace, actor, {"code": "petty-cash", "title": "تنخواه", "source": "petty-cash"})
    draft = types.current(entity)
    for step in draft.graph["steps"]:
        if step["type"] == "approval":
            step["assignee"] = {"type": "user", "user_id": str(actor.id)}
    draft.save()
    workflow_actions.publish(workspace, actor, draft.id, {})
    types.configure(entity, actor, {"code": entity.code, "state": "active", "requester_signature": False})
    saved = entity_records.save_record(entity, actor, {"values": {
        "title": "تنخواه روزانه", "letter_description": "خرید", "cash_amount": amount, "cash_expense": "ایاب و ذهاب",
    }})
    EntityRecord.objects.filter(id=saved["id"]).update(created_by=actor)
    row = EntityRecord.objects.get(id=saved["id"])
    base = f"/api/workspaces/{workspace.slug}/correspondence/{entity.code}/records/{row.id}/"
    assert client.post(base + "files/", {"file": SimpleUploadedFile("receipt.png", png())}).status_code == 201
    sent = client.post(base+"send/", {"revision": row.revision}, format="json")
    assert sent.status_code == 200, sent.data
    instance = WorkflowInstance.objects.get(pk=sent.data["workflow_id"])
    row.refresh_from_db()
    blocked = client.post(base+"approve/", {"revision": row.revision, "workflow_revision": instance.revision,
                                            "transition": "high" if target=="finance" else "manager_ok"}, format="json")
    assert blocked.status_code == 400
    assert "template" in blocked.data
    from plane.app.services import workflow_engine as engine_service
    options = engine_service.allowed_transitions(instance, engine_service.active_run(instance), actor, row.data)
    forward = [item["code"] for item in options if item["kind"] == "approve"]
    assert forward == (["high"] if target=="finance" else ["manager_ok"])
    monkeypatch.setattr(correspondence, "_signing_image", lambda *args: None)
    destination = correspondence.sign_and_approve(workspace, actor, entity.code, row.id, {
        "revision": row.revision, "workflow_revision": instance.revision, "transition": forward[0],
    })
    assert destination.current_step == target
    row.refresh_from_db()
    assert bool(row.data.get("cash_paid")) == (target == "done")


def test_review_does_not_replace_requester_or_approval_signature_slot(engine, monkeypatch):
    from plane.app.services import correspondence_documents as docs
    _, actor, _, _, row, _ = prepared(engine, monkeypatch)
    review = docs.receipt_values(row, actor, None, {"code": "audit", "type": "normal"})
    assert review["slot"] == "review_audit"
    assert review["image"] == ""
