import json
from datetime import timedelta
import pytest
from django.utils import timezone
from plane.db.models import Issue, IssueAssignee, Project, ProjectMember, State
from plane.app.services import ticket_core
from .test_ticket_five import org, ticket, grant, client_for
from .test_entity_engine import engine, endpoint

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def response(org, *, user="admin", **params):
    return client_for(org[user]).get(f'/api/workspaces/{org["workspace"].slug}/tasks/table/', {"tabs": "unified", "view": "all", "tab": "all", "include_counts": "false", **params})


def ids(result):
    assert result.status_code == 200, result.data
    return {str(row["item"]["id"]) for row in result.data["results"]}


def test_flat_tabs_use_the_exact_seven_terminal_statuses(org):
    terminal = [ticket(org, status=status) for status in ("done", "closed", "test_passed", "duplicate", "impossible", "not_bug", "merged")]
    active = [ticket(org, status=status) for status in ("todo", "in_progress", "testing", "initial_review", "review")]
    assert ids(response(org, tab="closed")) == {str(row.id) for row in terminal}
    assert ids(response(org, tab="active")) == {str(row.id) for row in active}
    assert ids(response(org)) == {str(row.id) for row in terminal + active}
    counts = response(org, counts_only="true").data["tab_counts"]
    assert list(counts) == ["all", "in_progress", "referred", "unreferred", "active", "overdue", "closed", "portal", "unassigned"]
    assert counts["all"] == 12 and counts["closed"] == 7


def test_waiting_customer_includes_project_triage_and_options_cover_all_pages(org):
    workspace = org["workspace"]
    projects = [Project.objects.create(workspace=workspace, name=f"Scope {i}", identifier=f"SC{i}") for i in range(2)]
    for project in projects:
        ProjectMember.objects.create(workspace=workspace, project=project, member=org["admin"], role=20)
    waiting = State.objects.create(workspace=workspace, project=projects[0], name="منتظر مشتری", group="triage")
    item = ticket(org, project=projects[0], state=waiting)
    other = ticket(org, project=projects[1])
    assert str(item.id) in ids(response(org, tab="waiting_customer"))
    options = response(org, options_for="project", page_size=1)
    assert options.status_code == 200, options.data
    assert {row["id"] for row in options.data["options"]} == {str(project.id) for project in projects}
    assert ids(response(org, column_filters=json.dumps({"project": [str(projects[1].id)]}))) == {str(other.id)}


def test_each_column_has_scoped_searchable_options_and_filters(org):
    issue = ticket(org, assignee=org["employee"], target_minutes=4320)
    for field in ("title", "reference", "project", "status", "priority", "deadline", "assignee", "creator", "created", "end"):
        options = response(org, options_for=field)
        assert options.status_code == 200, (field, options.data)
        assert options.data["options"], field
        selected = options.data["options"][0]["id"]
        assert str(issue.id) in ids(response(org, column_filters=json.dumps({field: [selected]})))
    options = response(org, options_for="assignee", options_q="employee")
    assert options.status_code == 200, options.data
    assert options.data["options"][0]["id"] == str(org["employee"].id)


def test_personal_tabs_and_options_never_expand_user_visibility(org):
    mine = ticket(org, assignee=org["employee"], name="Visible own")
    secret = ticket(org, assignee=org["outsider"], name="Secret unrelated")
    assert ids(response(org, user="employee")) == {str(mine.id)}
    options = response(org, user="employee", options_for="title")
    assert secret.name not in str(options.data)
    assert str(secret.id) not in str(options.data)
    assert ids(response(org, user="employee", tab="closed")) == set()


def test_column_options_and_filters_honor_field_read_permissions(org):
    from copy import deepcopy
    from plane.db.models import EntityType, FormLayout, FormVersion, OrganizationRole
    ticket(org, assignee=org["employee"])
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket", parent__isnull=True)
    form = FormLayout.objects.get(entity=entity)
    layout = deepcopy(form.published.schema)
    secret = OrganizationRole.objects.create(workspace=org["workspace"], name="Restricted title")
    title = next(binding for section in layout["sections"] for binding in section["bindings"] if binding.get("source") == "name")
    title["view_roles"] = [str(secret.id)]
    form.published = FormVersion.objects.create(layout=form, number=form.published.number + 1, schema=layout)
    form.save()
    assert response(org, user="employee", options_for="title").status_code == 403
    assert response(org, user="employee", options_for="engine:title").status_code == 403
    assert response(org, user="employee", column_filters=json.dumps({"title": [str(ticket(org).id)]})).status_code == 403


def test_referred_unassigned_and_overdue_tabs(org):
    issue = ticket(org, assignee=org["employee"])
    ticket_core.refer(org["workspace"], org["employee"], issue.id, {"user_id": str(org["colleague"].id), "reason": "پیگیری"})
    assert str(issue.id) in ids(response(org, tab="referred"))
    unassigned = ticket(org)
    assert str(unassigned.id) in ids(response(org, tab="unassigned"))
    overdue = ticket(org, assignee=org["employee"], status="in_progress", target_minutes=1440)
    Issue.objects.filter(pk=overdue.pk).update(target_anchor_at=timezone.now()-timedelta(days=2), target_at=timezone.now()-timedelta(days=1))
    assert str(overdue.id) in ids(response(org, tab="overdue"))


def test_unreferred_is_the_complement_of_referrals_and_keeps_personal_scope(org):
    mine = ticket(org, assignee=org["employee"])
    referred = ticket(org, assignee=org["employee"])
    ticket_core.refer(org["workspace"], org["employee"], referred.id, {"user_id": str(org["colleague"].id), "reason": "پیگیری"})
    secret = ticket(org, assignee=org["outsider"])
    assert ids(response(org, tab="unreferred")) == {str(mine.id), str(secret.id)}
    assert ids(response(org, user="employee", view="mine", tab="unreferred")) == {str(mine.id)}
    assert ids(response(org, user="employee", view="mine", tab="referred")) == {str(referred.id)}
    assert ids(response(org, tab="referred")) | ids(response(org, tab="unreferred")) == ids(response(org))
    counts = response(org, counts_only="true").data["tab_counts"]
    assert counts["referred"] == 1 and counts["unreferred"] == 2


def test_portal_and_waiting_customer_are_one_union_without_duplicates(org):
    from plane.db.models import EntityType, EntityRecord, PortalAccount
    workspace = org["workspace"]
    customer_type = EntityType.objects.create(workspace=workspace, code="customer", title="Customer")
    customer = EntityRecord.objects.create(workspace=workspace, entity=customer_type, number="Customer union", data={})
    account = PortalAccount.objects.create(workspace=workspace, customer_record=customer, username="union-customer")
    external = ticket(org, assignee=org["employee"], portal_account=account)
    waiting = ticket(org, assignee=org["employee"], portal_stage="awaiting_customer")
    both = ticket(org, assignee=org["employee"], portal_account=account, portal_stage="awaiting_customer")
    ticket(org, assignee=org["outsider"])
    expected = {str(row.id) for row in (external, waiting, both)}
    assert ids(response(org, tab="portal")) == expected
    assert ids(response(org, user="employee", view="mine", tab="portal")) == expected
    assert ids(response(org, tab="waiting_customer")) == expected
    counts = response(org, counts_only="true").data["tab_counts"]
    assert counts["portal"] == 3 and "waiting_customer" not in counts


def test_three_day_budget_is_72_hours_from_first_start_and_badges_include_days(engine):
    workspace, actor, client = engine
    from plane.db.models import SurfaceConfiguration
    SurfaceConfiguration.objects.update_or_create(workspace=workspace,code='work-calendar',defaults={'definition':{'shared_from':(timezone.localdate()+timedelta(days=1)).isoformat()}})
    result = client.post(endpoint(workspace, "entities/ticket/records/"), {
        "subtype": "ticket-other", "values": {"title": "Three day clock"},
        "target_duration": {"days": 3, "hours": 0},
    }, format="json")
    assert result.status_code == 201, result.data
    issue = Issue.objects.get(id=result.data["id"])
    assert issue.target_date is None and issue.target_started_at is None
    start = timezone.now()
    issue.status = "in_progress"
    ticket_core.on_saved(issue, ticket_core.TODO, False, now=start)
    issue.refresh_from_db()
    assert issue.target_at == start + timedelta(days=3)
    badge = ticket_core.deadline_badges([issue.id], workspace, now=start)[str(issue.id)]
    assert badge["target_minutes"] == 4320 and badge["started_at"]


def test_started_work_without_budget_still_exposes_an_elapsed_clock(org):
    issue = ticket(org, assignee=org["employee"])
    issue.status = "in_progress"
    ticket_core.on_saved(issue, ticket_core.TODO, False)
    badge = ticket_core.deadline_badges([issue.id], org["workspace"])[str(issue.id)]
    assert badge["started_at"] and badge["clock_target"] is None


def test_end_date_is_first_start_plus_day_budget_and_filters_exclude_unstarted_tickets(org):
    from zoneinfo import ZoneInfo
    from plane.db.models import SurfaceConfiguration
    SurfaceConfiguration.objects.update_or_create(workspace=org['workspace'],code='work-calendar',defaults={'definition':{'shared_from':(timezone.localdate()+timedelta(days=1)).isoformat()}})
    issue = ticket(org)
    issue = ticket_core.set_target(org["workspace"], org["admin"], issue.id, {
        "duration": {"days": 3, "hours": 0}, "reason": "Three calendar days",
    })
    waiting = ticket(org, target_minutes=4320)
    assert response(org, options_for="end").data["options"][0]["id"] == "__empty__"
    start = timezone.now()
    issue.status = "in_progress"
    ticket_core.on_saved(issue, ticket_core.TODO, False, now=start)
    issue.refresh_from_db()
    assert issue.target_at == start + timedelta(days=3)
    end_day = issue.target_at.astimezone(ZoneInfo("Asia/Tehran")).date().isoformat()
    assert ids(response(org, column_filters=json.dumps({"end": [end_day]}))) == {str(issue.id)}
    assert ids(response(org, column_filters=json.dumps({"end": ["__empty__"]}))) == {str(waiting.id)}
    assert end_day in {row["id"] for row in response(org, options_for="end").data["options"]}


def test_published_custom_columns_filter_all_visible_records_and_enforce_field_access(engine):
    from copy import deepcopy
    from plane.db.models import EntityType, FormLayout, FormVersion, FieldDefinition
    workspace, actor, client = engine
    entity = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    field = FieldDefinition.objects.create(workspace=workspace, code="table_note", title="Table note", kind="short_text", filterable=True)
    form = FormLayout.objects.get(entity=entity)
    layout = deepcopy(form.published.schema)
    layout["sections"][0]["bindings"].append({"field": field.code})
    form.published = FormVersion.objects.create(layout=form, number=form.published.number + 1, schema=layout)
    form.save()
    identifiers = []
    for note in ("Alpha", "Beta"):
        result = client.post(endpoint(workspace, "entities/ticket/records/"), {
            "subtype": "ticket-other", "values": {"title": note, "table_note": note},
        }, format="json")
        assert result.status_code == 201, result.data
        identifiers.append(result.data["id"])
    url = f"/api/workspaces/{workspace.slug}/tasks/table/"
    params = {"tabs": "unified", "view": "all", "tab": "all", "include_counts": "false"}
    result = client.get(url, {**params, "options_for": "engine:table_note", "page_size": 1})
    assert result.status_code == 200, result.data
    assert {row["label"] for row in result.data["options"]} == {"Alpha", "Beta"}
    alpha = next(row["id"] for row in result.data["options"] if row["label"] == "Alpha")
    filtered = client.get(url, {**params, "column_filters": json.dumps({"engine:table_note": [alpha]})})
    assert ids(filtered) == {str(identifiers[0])}
    assert client.get(url, {**params, "options_for": "engine:unknown"}).status_code == 400
    assert client.get(url, {**params, "column_filters": json.dumps({"engine:table_note": ["bad"]})}).status_code == 400


def test_published_relation_column_uses_readable_labels_and_safe_server_filter(engine):
    workspace, actor, client = engine
    project = client.post(endpoint(workspace, "entities/project/records/"), {"values": {"title": "Related project"}}, format="json")
    assert project.status_code == 201, project.data
    ticket_result = client.post(endpoint(workspace, "entities/ticket/records/"), {
        "subtype": "ticket-other", "values": {"title": "Linked ticket", "project": project.data["id"]},
    }, format="json")
    assert ticket_result.status_code == 201, ticket_result.data
    url = f"/api/workspaces/{workspace.slug}/tasks/table/"
    params = {"tabs": "unified", "view": "all", "tab": "all", "include_counts": "false"}
    result = client.get(url, {**params, "options_for": "engine:project"})
    assert result.status_code == 200, result.data
    assert result.data["options"][0]["label"] == "Related project"
    selected = result.data["options"][0]["id"]
    assert ids(client.get(url, {**params, "column_filters": json.dumps({"engine:project": [selected]})})) == {str(ticket_result.data["id"])}


@pytest.mark.parametrize("filters", [{"unknown": ["x"]}, {"project": ["bad-id"]}, {"deadline": ["-1"]}, {"created": ["bad-date"]}, {"status": ["bad"]}, {"title": "bad"}])
def test_invalid_column_filters_fail_closed(org, filters):
    assert response(org, column_filters=json.dumps(filters)).status_code == 400
