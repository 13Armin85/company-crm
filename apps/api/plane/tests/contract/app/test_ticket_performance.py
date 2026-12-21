"""Performance changes must preserve row visibility, totals and stored identities."""

from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.app.services import ticket_core as core
from plane.app.services.entity_issue_types import ensure_default_ticket_types
from plane.db.models import EntityType, FormLayout, Issue, IssueAssignee, IssueType
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_preset_totals_use_one_query_and_count_distinct_tickets(org):
    one = ticket(org, org["employee"])
    ticket(org, org["employee"], name="second")
    IssueAssignee.objects.create(workspace=org["workspace"], issue=one, assignee=org["outsider"])
    rows = Issue.objects.filter(workspace=org["workspace"], issue_assignee__isnull=False).distinct()
    expected = {key: core.preset_filter(rows, key, org["employee"]).count() for key in core.PRESETS}
    with CaptureQueriesContext(connection) as captured:
        counts = core.preset_counts(rows, org["employee"])
    assert counts == expected
    assert counts["all"] == counts["mine"] == 2
    assert len(captured) == 1


@pytest.mark.parametrize("params", [
    {"project_ids": "not-a-uuid"},
    {"assignee_ids": "not-a-uuid"},
    {"q": "x" * 301},
    {"q": "word " * 21},
    {"assignee_ids": ",".join(["unassigned"] * 101)},
])
def test_invalid_table_filters_return_validation_errors(org, params):
    response = client_for(org["employee"]).get(
        f'/api/workspaces/{org["workspace"].slug}/tasks/table/', params
    )
    assert response.status_code == 400, response.data


def test_type_label_migration_is_repeatable_and_keeps_ticket_and_form_ids(org):
    workspace = org["workspace"]
    native = IssueType.objects.get(workspace=workspace, external_id="ticket-support-solved")
    other = IssueType.objects.get(workspace=workspace, external_id="ticket-other")
    item = ticket(org, org["employee"])
    Issue.objects.filter(id=item.id).update(type=native)
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-support-solved")
    form_id = FormLayout.objects.get(entity=subtype).published_id
    count = IssueType.objects.filter(workspace=workspace).count()
    IssueType.objects.filter(pk=native.pk).update(name="با پشتیبانی حل شد")
    IssueType.objects.filter(pk=other.pk).update(name="سایر مشکلات")
    EntityType.objects.filter(pk=subtype.pk).update(title="با پشتیبانی حل شد")
    rename = import_module("plane.db.migrations.0181_ticket_type_labels").rename
    for _ in range(2):
        rename(apps, SimpleNamespace(connection=connection))
        ensure_default_ticket_types(workspace)
    native.refresh_from_db()
    other.refresh_from_db()
    subtype.refresh_from_db()
    item.refresh_from_db()
    assert native.name == subtype.title == "حل پشتیبانی"
    assert other.name == "سایر"
    assert item.type_id == native.id
    assert FormLayout.objects.get(entity=subtype).published_id == form_id
    assert IssueType.objects.filter(workspace=workspace).count() == count


def test_renamed_support_type_still_requires_confirmed_support_activity(org):
    from plane.app.services.workflow_engine import is_fast_path_ticket_type

    native = IssueType.objects.get(workspace=org["workspace"], external_id="ticket-support-solved")
    item = ticket(org, org["employee"])
    item.type = native
    assert native.name == "پشتیبانی نرم افزار"
    assert is_fast_path_ticket_type(native=item)


def test_personal_table_response_is_not_cacheable_by_shared_proxies(org):
    response = client_for(org["employee"]).get(
        f'/api/workspaces/{org["workspace"].slug}/tasks/table/', {"view": "mine"}
    )
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, no-store"
