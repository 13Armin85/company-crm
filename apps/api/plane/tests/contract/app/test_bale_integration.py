"""Bale flows use the real PostgreSQL test models and a synthetic HTTP provider."""
from datetime import timedelta
from http.server import ThreadingHTTPServer
from threading import Thread
import re

import pytest
from django.utils import timezone
from rest_framework.exceptions import APIException
from rest_framework.test import APIClient

from plane.app.integrations.bale import binding, delivery, notifications
from plane.app.integrations.bale.config import Config
from plane.app.integrations.bale.presentation import parse_date
from plane.app.integrations.bale.provider import BaleClient, BaleError
from plane.app.services import daily_reports, leave_requests
from plane.app.services.work_calendar import calendar_zone, local_today
from plane.db.models import (
    BaleAccount, BaleAudit, BaleBinding, BaleChallenge, BaleConversation, BaleCursor, BaleInbox, BaleOutbox, BaleWorkspace,
    DailyReport, LeaveRequest, Notification, OrganizationRole, RolePermission, UserOrganizationRole,
    WorkEvent, WorkEventBookmark, WorkspaceMember,
)
from plane.tests.bale_fake import FakeBale
from .test_ticket_five import client_for, grant, org, person, ticket

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("BALE_ENABLED", "true")
    fake = FakeBale()
    server = ThreadingHTTPServer(("127.0.0.1", 0), fake.handler())
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    config = Config("fake:test", f"http://127.0.0.1:{server.server_port}", "synthetic_crm_bot", 1, 20, 5, 14)
    provider = BaleClient(config)
    try:
        yield fake, config, provider
    finally:
        provider.close()
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def update(number, text, sender=101, *, chat_type="private", **extra):
    return {"update_id": number, "message": {
        "chat": {"type": chat_type, "id": sender},
        "from": {"id": sender, "first_name": "کاربر آزمون", "is_bot": False},
        "text": text, **extra,
    }}


@pytest.fixture
def scenario(org, fake):
    remote, config, provider = fake
    workspace, user = org["workspace"], org["employee"]
    grant(user, "Bale.Connect", "DailyReport.Submit", "LeaveRequest.Create", "WorkSchedule.ViewOwn", "Dashboard.Personal.Manage")
    grant(org["colleague"], "Bale.Connect")
    BaleWorkspace.objects.create(workspace=workspace, enabled=True, share_details=True)
    cursor = BaleCursor.objects.create(name="bale", provider_id=provider.identity()["id"])
    base = f"/api/workspaces/{workspace.slug}/"
    return org, workspace, user, cursor, base, remote, config, provider


def operation(scenario, update_id, command, **kwargs):
    _org, _workspace, _user, cursor, _base, _fake, _config, _provider = scenario
    delivery.persist(cursor, [update(update_id, command, **kwargs)])
    row = BaleInbox.objects.get(update_id=update_id)
    delivery.process(row.id)
    return BaleOutbox.objects.filter(inbox=row).first()


def pair(scenario, sender=101):
    _org, _workspace, user, _cursor, base, *_ = scenario
    client = client_for(user)
    response = client.post(base + "bale/account/", {"action": "issue"}, format="json")
    assert response.status_code == 200, response.data
    code = response.data["code"]
    assert not BaleChallenge.objects.filter(digest=code).exists()
    assert "کد دریافت شد" in operation(scenario, 1, "/link " + code, sender=sender).body["text"]
    assert not BaleBinding.objects.exists()
    response = client.post(base + "bale/account/", {"action": "confirm"}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["connected"]
    return client, BaleBinding.objects.get(user=user)


@pytest.mark.parametrize("with_custom_role", [False, True])
def test_every_active_member_can_pair_without_bale_role_grant(scenario, with_custom_role):
    _, workspace, user, _, base, *_ = scenario
    RolePermission.objects.filter(role__user_roles__user=user).delete()
    if not with_custom_role:
        UserOrganizationRole.objects.filter(workspace=workspace, user=user).delete()
    client = client_for(user)
    status = client.get(base + "bale/account/")
    assert status.status_code == 200 and status.data["available"]
    assert not status.data["can_manage"]
    _, link = pair(scenario)
    assert binding.permitted(link)
    assert client.get(base + "bale/admin/").status_code == 403
    assert "اجازه" in operation(scenario, 2, "/today").body["text"]
    assert "اجازه" in operation(scenario, 3, "/teamreports").body["text"]


def test_future_accounts_can_connect_but_disabled_workspaces_and_users_cannot(scenario):
    _, workspace, _, _, base, *_ = scenario
    user = person(workspace, "new-bale-member", codes=[])
    client = client_for(user)
    assert client.get(base + "bale/account/").data["available"]
    assert client.post(base + "bale/account/", {"action": "issue"}, format="json").status_code == 200
    BaleWorkspace.objects.filter(workspace=workspace).update(enabled=False)
    assert not client.get(base + "bale/account/").data["available"]
    assert client.post(base + "bale/account/", {"action": "issue"}, format="json").status_code == 403
    BaleWorkspace.objects.filter(workspace=workspace).update(enabled=True)
    user.is_active = False
    user.save(update_fields=["is_active"])
    assert client.post(base + "bale/account/", {"action": "issue"}, format="json").status_code == 403


def confirm(scenario, update_id, reply):
    assert reply.body.get("buttons"), reply.body
    code = reply.body["buttons"][0][0]["callback_data"].removeprefix("c:")
    return operation(scenario, update_id, f"/confirm {code}")


def test_pairing_csrf_opt_in_and_revocation(scenario):
    org, workspace, user, cursor, base, *_ = scenario
    csrf = APIClient(enforce_csrf_checks=True)
    csrf.force_login(user)
    assert csrf.post(base + "bale/account/", {"action": "issue"}, format="json").status_code == 403
    client, link = pair(scenario)
    assert not link.notifications
    assert client_for(org["colleague"]).post(base + "bale/account/", {"action": "confirm"}, format="json").status_code == 400
    menu = operation(scenario, 2, "/menu").body
    assert "میز کار" in menu["text"]
    assert menu["buttons"][0][0]["callback_data"] == "m:notices"
    client.post(base + "bale/account/", {"action": "pause"}, format="json")
    assert "کد را بفرستید" in operation(scenario, 3, "/menu").body["text"]
    client.post(base + "bale/account/", {"action": "resume"}, format="json")
    workspace_member = WorkspaceMember.objects.get(workspace=workspace, member=user)
    workspace_member.is_active = False
    workspace_member.save(update_fields=["is_active"])
    assert "کد را بفرستید" in operation(scenario, 4, "/menu").body["text"]
    assert not binding.permitted(BaleBinding.objects.get(pk=link.pk))


def test_group_forwarded_expired_and_replayed_claims_do_not_link(scenario):
    _, _, user, _cursor, base, *_ = scenario
    client = client_for(user)
    code = client.post(base + "bale/account/", {"action": "issue"}, format="json").data["code"]
    assert not operation(scenario, 1, "/link " + code, chat_type="group")
    assert not operation(scenario, 2, "/link " + code, forward_origin={"type": "user"})
    BaleChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert "منقضی" in operation(scenario, 3, "/link " + code).body["text"]
    assert not BaleBinding.objects.exists()
    code = client.post(base + "bale/account/", {"action": "issue"}, format="json").data["code"]
    assert "کد دریافت شد" in operation(scenario, 4, "/link " + code).body["text"]
    assert "منقضی" in operation(scenario, 5, "/link " + code, sender=102).body["text"]
    assert client.post(base + "bale/account/", {"action": "confirm"}, format="json").status_code == 200
    assert BaleAccount.objects.get().chat_id == 101
    assert not BaleChallenge.objects.exists()
    assert all(code not in str(payload) for payload in BaleInbox.objects.values_list("payload", flat=True))


def test_outbound_backoff_restart_and_bulk_notification_visibility(scenario):
    org, workspace, user, _, base, remote, config, provider = scenario
    client, link = pair(scenario)
    old = Notification.objects.create(workspace=workspace, receiver=user, title="old", entity_name="security", sender="new:future")
    client.post(base + "bale/account/", {"action": "notifications", "value": True}, format="json")
    current, other = Notification.objects.bulk_create([
        Notification(workspace=workspace, receiver=user, title="private title", message_stripped="private text",
                     entity_name="security", sender="new:future"),
        Notification(workspace=workspace, receiver=org["colleague"], title="other", entity_name="security", sender="new:future"),
    ])
    assert notifications.reconcile(20, 14) == 1
    assert notifications.reconcile(20, 14) == 0
    assert not BaleOutbox.objects.filter(notification__in=[old, other]).exists()
    delivery.deliver(config, provider)  # drain the pairing reply
    row = BaleOutbox.objects.get(notification=current)
    if row.status == BaleOutbox.Status.DELIVERED:
        current = Notification.objects.create(workspace=workspace, receiver=user, title="another private title",
                                              entity_name="security", sender="new:future")
        assert notifications.reconcile(20, 14) == 1
        row = BaleOutbox.objects.get(notification=current)
    remote.responses.append((429, 24))
    delivery.deliver(config, provider)
    row.refresh_from_db()
    assert row.status == BaleOutbox.Status.PENDING and row.attempts == 1
    assert row.next_attempt_at > timezone.now() + timedelta(seconds=20)
    BaleOutbox.objects.filter(pk=row.pk).update(next_attempt_at=timezone.now())
    assert delivery.deliver(config, provider) == 0  # Provider retry window survives a new cycle.
    BaleCursor.objects.filter(pk="bale").update(delivery_paused_until=timezone.now())
    with_restarted_client = BaleClient(config)
    try:
        delivery.deliver(config, with_restarted_client)
    finally:
        with_restarted_client.close()
    row.refresh_from_db()
    current.refresh_from_db()
    assert row.status == BaleOutbox.Status.DELIVERED and row.receipt
    assert not current.read_at and not row.body
    assert "اعلان جدید" in remote.sent[-1]["text"] and "private" in remote.sent[-1]["text"]
    assert remote.sent[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].startswith("n:")
    message = operation(scenario, 3, "/readall")
    assert confirm(scenario, 4, message)
    current.refresh_from_db()
    assert current.read_at is not None


def test_tx_rollback_is_not_delivered_and_revocation_skips_queue(scenario):
    from django.db import transaction

    org, workspace, user, _, base, remote, config, provider = scenario
    client, _ = pair(scenario)
    client.post(base + "bale/account/", {"action": "notifications", "value": True}, format="json")
    with transaction.atomic():
        Notification.objects.create(workspace=workspace, receiver=user, entity_name="security", sender="new:fake", title="discard")
        transaction.set_rollback(True)
    assert notifications.reconcile(20, 14) == 0
    notice = Notification.objects.create(workspace=workspace, receiver=user, entity_name="security", sender="new:fake", title="skip")
    assert notifications.reconcile(20, 14) == 1
    WorkspaceMember.objects.filter(workspace=workspace, member=user).update(is_active=False)
    delivery.deliver(config, provider)
    assert BaleOutbox.objects.get(notification=notice).status == BaleOutbox.Status.SKIPPED
    assert not any("اعلان جدید" in row["text"] for row in remote.sent)


def test_calendar_report_and_leave_writes_use_canonical_web_records(scenario):
    org, workspace, user, _cursor, base, *_ = scenario
    client, link = pair(scenario)
    day = local_today(workspace)
    future = day + timedelta(days=3)
    prepared = operation(scenario, 2, f"/event personal | یادآوری آزمایشی | {future} | {future}")
    assert not WorkEvent.objects.filter(created_by=user).exists()
    registered = confirm(scenario, 3, prepared)
    assert "رویداد" in registered.body["text"], registered.body
    event = WorkEvent.objects.get(created_by=user)
    assert event.all_day and event.title == "یادآوری آزمایشی"
    assert WorkEventBookmark.objects.filter(event=event, user=user).exists()
    response = client.get(base + "work-calendar/", {"start": future, "end": future})
    assert response.status_code == 200 and response.data["events"][0]["id"] == str(event.pk)
    delivery.process(BaleInbox.objects.get(update_id=3).pk)
    assert WorkEvent.objects.filter(created_by=user).count() == 1

    operation(scenario, 4, f"/report {day}")
    operation(scenario, 5, "/reportadd done | گزارش آزمایشی")
    prepared = operation(scenario, 6, "/reportsave draft")
    assert not DailyReport.objects.filter(workspace=workspace, user=user, work_date=day).exists()
    result = confirm(scenario, 7, prepared)
    assert "نسخه" in result.body["text"], result.body
    report = DailyReport.objects.get(workspace=workspace, user=user, work_date=day)
    response = client.get(base + f"daily-reports/day/{day}/")
    assert response.status_code == 200 and response.data["report"]["id"] == str(report.pk)
    assert response.data["report"]["items"][0]["text"] == "گزارش آزمایشی"

    later = future + timedelta(days=10)
    prepared = operation(scenario, 8, f"/leavenew daily | {future} | {later}")
    assert prepared.body.get("buttons"), prepared.body
    result = confirm(scenario, 9, prepared)
    leave = LeaveRequest.objects.get(workspace=workspace, requester=user)
    assert leave.status == "draft" and "پیش‌نویس" in result.body["text"]
    assert any(button.get("url", "").endswith(f"/leave-requests/{leave.pk}")
               for row in result.body["buttons"] for button in row)
    response = client.get(base + f"leave/requests/{leave.pk}/")
    assert response.status_code == 200 and response.data["id"] == str(leave.pk)
    assert set(BaleAudit.objects.filter(workspace=workspace, actor=user).values_list("action", flat=True)) >= {
        "event.create", "report.save", "leave.create",
    }


def test_concurrent_web_report_and_stale_confirmation_are_preserved(scenario):
    _org, workspace, user, _, _, *_ = scenario
    pair(scenario)
    day = local_today(workspace)
    operation(scenario, 2, f"/report {day}")
    operation(scenario, 3, "/reportadd done | edited in Bale")
    prepared = operation(scenario, 4, "/reportsave draft")
    daily_reports.save_day(workspace, user, day, {"items": [{"kind": "done", "text": "saved on web"}]})
    response = confirm(scenario, 5, prepared)
    assert "تغییر" in response.body["text"]
    assert "edited in Bale" in operation(scenario, 6, "/reportchanges").body["text"]
    report = DailyReport.objects.get(workspace=workspace, user=user, work_date=day)
    assert list(report.items.values_list("text", flat=True)) == ["saved on web"]


def test_work_today_matches_visibility_and_protected_event_is_not_readable(scenario):
    org, workspace, user, _, _, *_ = scenario
    pair(scenario)
    day = local_today(workspace)
    ticket(org, user, name="Assigned synthetic work", target_date=day)
    ticket(org, org["outsider"], creator=org["outsider"], name="Hidden synthetic work", target_date=day)
    reply = operation(scenario, 2, "/today today")
    assert "Assigned synthetic work" in reply.body["text"], reply.body
    assert "Hidden synthetic work" not in reply.body["text"]
    button = next(button for row in reply.body["buttons"] for button in row if "Assigned synthetic work" in button["text"])
    action = button["callback_data"].removeprefix("a:")
    command = BaleConversation.objects.get(account__sender_id=101).state["refs"][action]["value"]
    token = re.fullmatch(r"/task ([A-Za-z0-9_-]+)", command)[1]
    assert "Assigned synthetic work" in operation(scenario, 3, "/task " + token).body["text"]
    assert "در دسترس نیست" in operation(scenario, 4, "/eventshow " + token).body["text"]


class Keyboard:
    def __init__(self, scenario, message_id=2):
        self.scenario = scenario
        self.message_id = message_id

    def send(self, text):
        reply = operation(self.scenario, self.message_id, text)
        self.message_id += 1
        return reply

    def press(self, reply, label):
        return self.press_buttons(reply.body["buttons"], label)

    def press_buttons(self, buttons, label):
        button = next(button for row in buttons for button in row if button["text"] == label)
        cursor = self.scenario[3]
        delivery.persist(cursor, [{"update_id": self.message_id, "callback_query": {
            "id": f"keyboard-{self.message_id}", "data": button["callback_data"],
            "from": {"id": 101, "is_bot": False}, "message": {"chat": {"id": 101, "type": "private"}},
        }}])
        inbox = BaleInbox.objects.get(update_id=self.message_id)
        delivery.process(inbox.pk)
        self.message_id += 1
        return BaleOutbox.objects.get(inbox=inbox)


def administrator(workspace, user):
    role, _ = OrganizationRole.objects.get_or_create(workspace=workspace, system_key="admin", defaults={"name": "مدیر"})
    return UserOrganizationRole.objects.create(workspace=workspace, user=user, role=role)


def button_labels(reply):
    return [button["text"] for row in reply.body["buttons"] for button in row]


def pick_date(keyboard, reply, day):
    from plane.app.integrations.bale.presentation import number
    from plane.app.services.entity_view_export import jalali

    label = number(int(jalali(day).split("/")[2]))
    if day == local_today(keyboard.scenario[1]):
        label += "◉"
    return keyboard.press(reply, label)


def test_admin_calendar_tasks_keep_date_titles_and_personal_scope(scenario):
    org, workspace, user, *_ = scenario
    role = administrator(workspace, user)
    pair(scenario)
    keyboard = Keyboard(scenario)
    day = local_today(workspace) - timedelta(days=15)
    own = ticket(org, user, creator=user, name="Own scheduled task", target_date=day)
    other = ticket(org, org["colleague"], name="Other scheduled task", start_date=day)
    ticket(org, org["outsider"], name="Different date task", target_date=day + timedelta(days=1))
    home = keyboard.send("/menu")
    assert "👥 کارهای همهٔ افراد" in button_labels(home)
    calendar = keyboard.send(f"/taskcalendar all | {day}")
    assert all(len(row) == 7 for row in calendar.body["buttons"][:-2])
    listing = pick_date(keyboard, calendar, day)
    assert own.name in listing.body["text"] and other.name in listing.body["text"]
    assert "Different date task" not in listing.body["text"]
    personal = keyboard.press(listing, "کارهای من")
    assert own.name in personal.body["text"] and other.name not in personal.body["text"]
    all_work = keyboard.press(personal, "کارهای همهٔ افراد")
    target = next(label for label in button_labels(all_work) if other.name in label)
    assert other.name in keyboard.press(all_work, target).body["text"]
    agenda = keyboard.send(f"/calendar day | {day}")
    assert own.name in keyboard.press(agenda, "📋 کارهای من").body["text"]
    assert other.name in keyboard.press(agenda, "کارهای همهٔ افراد").body["text"]
    role.delete()
    assert other.name not in keyboard.press(all_work, target).body["text"]
    assert "اجازه" in keyboard.send(f"/taskcalendar all | {day}").body["text"]


def test_regular_tasks_titles_and_delegated_scope_match_web(scenario):
    org, workspace, user, _, base, *_ = scenario
    client, _ = pair(scenario)
    keyboard = Keyboard(scenario)
    day = local_today(workspace)
    own = ticket(org, user, name="Authorized ticket title", target_date=day)
    other = ticket(org, org["outsider"], creator=org["outsider"], name="Scoped ticket title", target_date=day)
    BaleWorkspace.objects.filter(workspace=workspace).update(share_details=False)
    assert "👥 کارهای همهٔ افراد" not in button_labels(keyboard.send("/menu"))
    assert "گزارش‌های دیگران" not in button_labels(keyboard.send("/menu"))
    assert "اجازه" in keyboard.send(f"/today all | {day} | 1 | all").body["text"]
    listing = keyboard.send(f"/today all | {day}")
    assert own.name in listing.body["text"] and other.name not in listing.body["text"]
    grant(user, "Issue.ViewUnprojected")
    listing = keyboard.send(f"/today all | {day} | 1 | all")
    web = client.get(base + "tasks/table/", {"tabs": "unified", "view": "all", "tab": "all", "page_size": 100})
    assert web.status_code == 200
    assert other.name in listing.body["text"]
    assert {str(own.pk), str(other.pk)} <= {str(row["item"]["id"]) for row in web.data["results"]}
    RolePermission.objects.filter(role__user_roles__user=user, permission__code="Issue.ViewUnprojected").delete()
    assert "اجازه" in keyboard.press(listing, "کارهای همهٔ افراد").body["text"]


def test_admin_report_calendar_reads_others_without_touching_own_draft(scenario):
    org, workspace, user, _, base, *_ = scenario
    role = administrator(workspace, user)
    client, _ = pair(scenario)
    keyboard = Keyboard(scenario)
    day = local_today(workspace) - timedelta(days=20)
    other = org["colleague"]
    grant(other, "DailyReport.Submit")
    narrative = "Colleague daily narrative " + "آ" * 1900 + " پایان کامل"
    daily_reports.save_day(workspace, other, day, {"items": [
        {"kind": "done", "text": narrative}, {"kind": "done", "text": "Second report activity"},
    ]})
    keyboard.send(f"/report {day}")
    keyboard.send("/reportadd done | My unsaved narrative")
    before = BaleConversation.objects.get(account__sender_id=101).state["report"]
    calendar = keyboard.send(f"/reportcalendar team | {day}")
    listing = pick_date(keyboard, calendar, day)
    labels = button_labels(listing)
    assert not any(label.startswith(user.display_name + " ·") for label in labels)
    target = next(label for label in labels if label.startswith(other.display_name + " ·"))
    opened = keyboard.press(listing, target)
    assert narrative in opened.body["text"]
    assert len(opened.body["text"]) < 4000
    assert "Second report activity" in keyboard.press(opened, "بعدی ›").body["text"]
    assert not any("ویرایش" in label or "حذف" in label for label in button_labels(opened))
    assert BaleConversation.objects.get(account__sender_id=101).state["report"] == before
    assert not DailyReport.objects.filter(user=user).exists()
    web = client.get(base + "daily-reports/team/", {"date": day.isoformat()})
    assert web.status_code == 200, web.data
    assert all(row["person"]["id"] != str(user.pk) for row in web.data["people"])
    BaleWorkspace.objects.filter(workspace=workspace).update(share_details=False)
    assert narrative not in keyboard.press(listing, target).body["text"]
    role.delete()
    rejected = keyboard.press(listing, target)
    assert "Colleague daily narrative" not in rejected.body["text"]
    assert "در دسترس نیست" in rejected.body["text"] or "اجازه" in rejected.body["text"]


def test_report_team_permission_preserves_hierarchy_and_revocation(scenario):
    org, workspace, user, *_ = scenario
    pair(scenario)
    keyboard = Keyboard(scenario)
    day = local_today(workspace) - timedelta(days=7)
    assert "اجازه" in keyboard.send(f"/teamreports {day}").body["text"]
    grant(user, "DailyReport.Team.View")
    assert "زیرمجموعه‌ای" in keyboard.send(f"/teamreports {day}").body["text"]
    org["team"].manager = user
    org["team"].save(update_fields=["manager"])
    listing = keyboard.send(f"/teamreports {day}")
    labels = button_labels(listing)
    assert any(label.startswith(org["colleague"].display_name + " ·") for label in labels)
    assert not any(label.startswith(org["outsider"].display_name + " ·") for label in labels)
    target = next(label for label in labels if label.startswith(org["colleague"].display_name + " ·"))
    assert org["colleague"].display_name in keyboard.press(listing, target).body["text"]
    grant(user, "Report.ViewAll")
    expanded = keyboard.send(f"/teamreports {day}")
    assert any(label.startswith(org["outsider"].display_name + " ·") for label in button_labels(expanded))
    RolePermission.objects.filter(role__user_roles__user=user,
                                  permission__code__in=["DailyReport.Team.View", "Report.ViewAll"]).delete()
    assert "اجازه" in keyboard.send(f"/reportcalendar team | {day}").body["text"]


def test_native_calendar_and_guided_personal_event(scenario):
    _, workspace, user, *_ = scenario
    pair(scenario)
    keyboard = Keyboard(scenario)
    home = keyboard.send("/start")
    month = keyboard.press(home, "📅 تقویم")
    assert all(len(row) == 7 for row in month.body["buttons"][:-4])
    assert len(month.body["buttons"][0]) == 7
    month = keyboard.press(month, "‹ ماه بعد")
    month = keyboard.press(month, "ماه قبل ›")
    day_button = next(button["text"] for row in month.body["buttons"] for button in row if "◉" in button["text"])
    day = keyboard.press(month, day_button)
    event = keyboard.press(day, "＋ ثبت رویداد")
    title = keyboard.press(event, "یادآوری شخصی")
    assert "عنوان" in title.body["text"]
    calendar = keyboard.send("جلسهٔ آزمون | رزرو")
    date = next(button["text"] for row in calendar.body["buttons"] for button in row if "◉" in button["text"])
    review = keyboard.press(calendar, date)
    assert not WorkEvent.objects.filter(created_by=user).exists()
    keyboard.press(review, "تأیید و ثبت")
    record = WorkEvent.objects.get(created_by=user)
    assert record.title == "جلسهٔ آزمون | رزرو" and record.all_day
    assert record.starts_at.astimezone(calendar_zone(workspace)).date() == local_today(workspace)
    refreshed = keyboard.send("/calendar month")
    assert any("◉•" in button["text"] for row in refreshed.body["buttons"] for button in row)
    today = next(button["text"] for row in refreshed.body["buttons"] for button in row if "◉•" in button["text"])
    agenda = keyboard.press(refreshed, today)
    event_button = next(button["text"] for row in agenda.body["buttons"] for button in row if record.title in button["text"])
    assert record.title in keyboard.press(agenda, event_button).body["text"]


def test_notification_content_uses_web_text_and_current_authorized_source(scenario):
    org, workspace, user, *_ = scenario
    _, link = pair(scenario)
    issue = ticket(org, user, name="Synthetic appointment", target_date=local_today(workspace))
    notice = Notification.objects.create(
        workspace=workspace, receiver=user, entity_name="issue", entity_identifier=issue.pk,
        sender="crm:ticket:status", title="تغییر وضعیت تیکت", message_html="<p>توضیح رخداد</p><p>سطر دوم &amp; نتیجه</p>",
        data={"issue": {"name": "Private snapshot"}},
    )
    from plane.app.integrations.bale.operations import Context

    ctx = Context(link)
    text = notifications.message(notice, ctx)
    assert issue.name in text and "Private snapshot" not in text
    assert "توضیح رخداد\nسطر دوم & نتیجه" in text and "<p>" not in text
    BaleWorkspace.objects.filter(workspace=workspace).update(share_details=False)
    assert issue.name in notifications.message(notice, ctx)
    assert "توضیح رخداد" in notifications.message(notice, ctx)


def test_notification_long_text_buttons_push_and_read_preserve_authorization(scenario):
    org, workspace, user, _, base, remote, config, provider = scenario
    client, link = pair(scenario)
    client.post(base + "bale/account/", {"action": "notifications", "value": True}, format="json")
    BaleWorkspace.objects.filter(workspace=workspace).update(share_details=False)
    body = "\n".join(f"بخش {i} " + "آ" * 700 for i in range(12))
    notice = Notification.objects.create(workspace=workspace, receiver=user, entity_name="security", sender="crm:login",
                                         title="اعلان قابل مشاهده در بله", message_stripped=body)
    hidden = Notification.objects.create(workspace=workspace, receiver=org["colleague"], entity_name="security",
                                          sender="crm:login", title="اعلان دیگران", message_stripped="متن خارج از دسترسی")
    assert notifications.reconcile(20, 14) == 1
    delivery.deliver(config, provider)
    outbox = BaleOutbox.objects.get(notification=notice)
    assert outbox.status == BaleOutbox.Status.DELIVERED
    push = next(row for row in remote.sent if "اعلان قابل مشاهده در بله" in row["text"])
    assert "بخش 0" in push["text"] and len(push["text"]) < 3900
    keyboard = Keyboard(scenario)
    opened = keyboard.press_buttons(push["reply_markup"]["inline_keyboard"], "مشاهدهٔ اعلان")
    seen = opened.body["text"]
    while "بعدی ›" in button_labels(opened):
        opened = keyboard.press(opened, "بعدی ›")
        seen += opened.body["text"]
        assert len(opened.body["text"]) < 3900
    assert "بخش 11" in seen and "متن خارج از دسترسی" not in seen
    notice.refresh_from_db()
    assert notice.read_at is None
    keyboard.press(opened, "✓ خواندم")
    notice.refresh_from_db()
    assert notice.read_at is not None and hidden.read_at is None
    listing = keyboard.send("/notifications")
    title = next(label for label in button_labels(listing) if "اعلان قابل مشاهده در بله" in label)
    notice.archived_at = timezone.now()
    notice.save(update_fields=["archived_at"])
    rejected = keyboard.press(listing, title)
    assert "در دسترس نیست" in rejected.body["text"]


def test_recent_button_targets_survive_postgres_jsonb_key_reordering(scenario, monkeypatch):
    from plane.app.integrations.bale.conversation import Conversation
    from plane.app.integrations.bale.operations import Context

    _, link = pair(scenario)
    context = Context(link)
    chat = Conversation(context)
    chat.state["refs"] = {f"z{i:07d}": {"kind": "action", "value": "/menu"} for i in range(119)}
    labels = iter(["00000000", "00000001"])
    monkeypatch.setattr("plane.app.integrations.bale.conversation.secrets.token_urlsafe", lambda _: next(labels))
    target = chat.reference("notification", "synthetic-notice")
    chat.save()
    # A real database round trip puts the newest lexical-smallest key first.
    reopened = Conversation(context)
    assert next(iter(reopened.state["refs"])) == target
    reopened.action("ادامه", f"/notice {target} | 2")
    reopened.save()
    restored = Conversation(context)
    assert restored.resolve("notification", target) == "synthetic-notice"
    assert len(restored.state["refs"]) == 120
    assert "z0000000" not in restored.state["refs"]


def test_notice_buttons_enable_delivery_and_open_inbox(scenario):
    _, workspace, user, _, _, remote, config, provider = scenario
    _, link = pair(scenario)
    keyboard = Keyboard(scenario)
    inbox = keyboard.press(keyboard.send("/start"), "🔔 اعلان‌ها")
    confirm = keyboard.press(inbox, "فعال‌سازی اعلان خودکار")
    link.refresh_from_db()
    assert not link.notifications
    keyboard.press(confirm, "تأیید و ثبت")
    link.refresh_from_db()
    assert link.notifications
    notice = Notification.objects.create(workspace=workspace, receiver=user, entity_name="security",
                                         sender="new:future", title="Synthetic")
    assert notifications.reconcile(20, 14) == 1
    delivery.deliver(config, provider)
    push = next(item for item in remote.sent if item["text"].startswith("🔔 اعلان جدید"))
    keyboard.press_buttons(push["reply_markup"]["inline_keyboard"], "همهٔ اعلان‌ها")
    review = keyboard.press_buttons(push["reply_markup"]["inline_keyboard"], "مشاهدهٔ اعلان")
    keyboard.press(review, "✓ خواندم")
    notice.refresh_from_db()
    assert notice.read_at is not None


def test_hourly_leave_clock_buttons_and_stale_selection(scenario):
    pair(scenario)
    keyboard = Keyboard(scenario)
    modes = keyboard.press(keyboard.send("/leave"), "＋ ثبت مرخصی")
    dates = keyboard.press(modes, "مرخصی ساعتی")
    today = next(button["text"] for row in dates.body["buttons"] for button in row if "◉" in button["text"])
    start = keyboard.press(dates, today)
    hours = keyboard.press(start, "انتخاب ساعت و دقیقه")
    minutes = keyboard.press(hours, "۰۹")
    end = keyboard.press(minutes, "۰۹:۱۵")
    assert "ساعت پایان" in end.body["text"]
    assert "در دسترس نیست" in keyboard.press(minutes, "۰۹:۲۰").body["text"]
    invalid = keyboard.press(end, "۰۸:۰۰")
    assert "پس از" in invalid.body["text"]
    people = keyboard.press(invalid, "۱۰:۰۰")
    assert "جانشین" in people.body["text"]
    assert not LeaveRequest.objects.exists()


def test_guided_leave_and_admin_view_recheck_permission(scenario):
    org, workspace, user, *_ = scenario
    pair(scenario)
    day = local_today(workspace)
    keyboard = Keyboard(scenario)
    form = keyboard.press(keyboard.send("/leave"), "＋ ثبت مرخصی")
    dates = keyboard.press(form, "مرخصی روزانه")
    today = next(button["text"] for row in dates.body["buttons"] for button in row if "◉" in button["text"])
    end = keyboard.press(dates, today)
    people = keyboard.press(end, today)
    reason = keyboard.press(people, "ادامه")
    preview = keyboard.press(reason, "مرور و ذخیره")
    if "سازگار نیست" in preview.body["text"]:
        # The moving fixture's current day can be a non-working day. Choose a
        # range through next week using the same callback date picker.
        start = next(button["text"] for row in preview.body["buttons"] for button in row if "◉" in button["text"])
        end = keyboard.press(preview, start)
        end = keyboard.press(end, "‹ ماه بعد")
        first = next(button["text"] for row in end.body["buttons"] for button in row if button["text"] == "۱")
        reason = keyboard.press(keyboard.press(end, first), "ادامه")
        preview = keyboard.press(reason, "مرور و ذخیره")
    assert "مدت محاسبه‌شده" in preview.body["text"]
    saved = keyboard.press(preview, "تأیید و ثبت")
    own = LeaveRequest.objects.get(requester=user)
    assert own.status == LeaveRequest.Status.DRAFT
    detail = keyboard.press(saved, "مشاهدهٔ درخواست")
    edit = keyboard.press(detail, "ویرایش پیش‌نویس")
    assert "نوع مرخصی" in edit.body["text"]
    keyboard.press(edit, "لغو فرم")
    other = org["colleague"]
    grant(other, "LeaveRequest.Create")
    other_request = leave_requests.create(workspace, other, {
        "mode": "daily", "start_date": day.isoformat(), "end_date": (day + timedelta(days=6)).isoformat(),
    })
    assert "اجازه" in keyboard.send("/leaveall").body["text"]
    grant(user, "LeaveRequest.ViewAll")
    listing = keyboard.press(keyboard.send("/leave"), "درخواست‌های کارکنان")
    target = next(button["text"] for row in listing.body["buttons"] for button in row if other.display_name in button["text"])
    opened = keyboard.press(listing, target)
    assert other.display_name in opened.body["text"]
    assert not any("لغو درخواست" in button["text"] for row in opened.body["buttons"] for button in row)
    RolePermission.objects.filter(role__user_roles__user=user, permission__code="LeaveRequest.ViewAll").delete()
    rejected = keyboard.press(listing, target).body["text"]
    assert "در دسترس نیست" in rejected or "اجازه" in rejected
    assert LeaveRequest.objects.filter(pk=other_request.pk).exists()


def test_provider_cursor_advances_after_persist_and_replay_is_idempotent(scenario):
    _, _, _, cursor, _, remote, config, provider = scenario
    remote.pending += [update(15, "/start"), update(16, "/start", chat_type="group")]
    updates = provider.updates(cursor.offset, 1)
    assert remote.offsets[-1] == 0 and cursor.offset == 0
    delivery.persist(cursor, updates)
    assert cursor.offset == 17 and BaleInbox.objects.count() == 2
    delivery.persist(cursor, updates)
    assert BaleInbox.objects.count() == 2
    cursor.refresh_from_db()
    assert provider.updates(cursor.offset, 1) == []
    delivery.tick(config, provider, cursor, ensure_leader=lambda: None, idle=False)
    assert remote.offsets[-1] == 17 and len(remote.sent) == 1


def test_provider_failures_and_date_validation(fake):
    remote, config, provider = fake
    assert "fake:test" not in repr(config)
    assert provider.identity()["id"] == 42 and not provider.webhook_active()
    remote.webhook = "https://existing.example.test/webhook"
    assert provider.webhook_active()
    remote.responses.append((429, 17))
    with pytest.raises(BaleError) as failure:
        provider.send(7, "synthetic")
    assert failure.value.retry_after == 17 and "fake:test" not in str(failure.value)
    remote.responses.append((400, 0))
    provider.send(7, "عنوان", [[{"text": "منو", "callback_data": "m:home"}],
                               [{"text": "سامانه", "url": "http://internal.test/inbox"}]])
    assert remote.sent[-1]["reply_markup"]["inline_keyboard"] == [[{"text": "منو", "callback_data": "m:home"}]]
    assert parse_date("۱۴۰۵/۱۰/۰۹").isoformat() == "2026-12-30"
    with pytest.raises(APIException):
        parse_date("۱۴۰۵/۱۲/۳۰")


def test_roles_and_workspace_scope_are_rechecked_after_pairing(scenario):
    org, workspace, user, _, base, *_ = scenario
    client, link = pair(scenario)
    assert client_for(org["colleague"]).get(base + "bale/admin/").status_code == 403
    assert client.get(base.replace(workspace.slug, "workspace-the-user-does-not-belong-to") + "bale/account/").status_code == 403
    assert "اجازه" in operation(scenario, 2, "/workspace workspace-other").body["text"]
    assert not BaleBinding.objects.filter(user=org["colleague"]).exists()
    assert client.get(base + "bale/changes/").data["active"]
    client.post(base + "bale/account/", {"action": "disconnect"}, format="json")
    assert not client.get(base + "bale/changes/").data["active"]
    assert not BaleBinding.objects.filter(pk=link.pk).exists()


def test_new_binding_cannot_take_another_users_private_chat(scenario):
    org, _, _, _, base, *_ = scenario
    pair(scenario)
    other = client_for(org["colleague"])
    challenge = other.post(base + "bale/account/", {"action": "issue"}, format="json").data["code"]
    rejected = operation(scenario, 2, "/link " + challenge)
    assert "معتبر نیست" in rejected.body["text"]
    assert other.post(base + "bale/account/", {"action": "confirm"}, format="json").status_code == 400
    assert BaleBinding.objects.count() == 1


def test_callback_matches_account_operation_and_is_one_time(scenario):
    _, _, user, cursor, *_ = scenario
    pair(scenario)
    future = timezone.localdate() + timedelta(days=2)
    preview = operation(scenario, 2, f"/event personal | هشدار آزمایشی | {future} | {future}")
    callback = preview.body["buttons"][0][0]["callback_data"]
    def press(update_id, sender, data):
        update = {
            "update_id": update_id,
            "callback_query": {"id": "synthetic", "from": {"id": sender, "is_bot": False},
                               "message": {"chat": {"id": sender, "type": "private"}}, "data": data},
        }
        delivery.persist(cursor, [update])
        delivery.process(BaleInbox.objects.get(update_id=update_id).pk)
    press(3, 102, callback)
    bad_token = callback[:-1] + ("a" if callback[-1] != "a" else "b")
    press(4, 101, bad_token)
    assert not WorkEvent.objects.filter(created_by=user).exists()
    press(5, 101, callback)
    press(6, 101, callback)
    assert WorkEvent.objects.filter(created_by=user).count() == 1


def test_only_one_poller_acquires_postgresql_lease():
    from django.core.management.base import CommandError
    from plane.db.management.commands.bale_bot import leadership

    with leadership() as check:
        check()
        with pytest.raises(CommandError, match="already holds"):
            with leadership():
                pytest.fail("A second poller acquired the same lease")
    with leadership() as recovered:
        recovered()


def test_workspace_switch_scopes_opaque_references(scenario):
    from plane.app.services.permission_registry import bootstrap_workspace_access
    from plane.db.models import Workspace

    _org, workspace, user, _, _, *_ = scenario
    client, link = pair(scenario)
    other = Workspace.objects.create(owner=user, name="second isolated company", slug="second-bale-test")
    WorkspaceMember.objects.create(workspace=other, member=user, role=20)
    bootstrap_workspace_access(other)
    BaleWorkspace.objects.create(workspace=other, enabled=True)
    day = local_today(workspace)
    prepared = operation(scenario, 2, f"/event personal | Scoped event | {day} | {day}")
    assert prepared.body.get("buttons"), prepared.body
    other_path = f"/api/workspaces/{other.slug}/bale/account/"
    code = client.post(other_path, {"action": "issue"}, format="json").data["code"]
    operation(scenario, 3, "/link " + code)
    response = client.post(other_path, {"action": "confirm"}, format="json")
    assert response.status_code == 200, response.data
    assert BaleBinding.objects.filter(user=user).count() == 2
    token = prepared.body["buttons"][0][0]["callback_data"].removeprefix("c:")
    rejected = operation(scenario, 4, "/confirm " + token)
    assert "در دسترس نیست" in rejected.body["text"]
    assert not WorkEvent.objects.filter(created_by=user).exists()
    assert "فضای کاری فعال شد" in operation(scenario, 5, "/workspace " + workspace.slug).body["text"]
    link.account.refresh_from_db()
    assert link.account.active_workspace_id == workspace.id
