"""Relation export metadata is resolved once, while each download rechecks access."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.app.services.entity_query import EntityQuery
from plane.app.services.entity_view_export import export_cell
from .test_entity_engine import engine, make_entity

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_repeated_relation_cells_do_not_rebuild_the_child_query(engine):
    workspace, actor, client = engine
    child, _ = make_entity(engine, [{"code": "region", "kind": "short_text", "title": "منطقه"}], code="export-region")
    entity, _ = make_entity(
        engine,
        [{"code": "company", "kind": "relation", "title": "شرکت", "relation_entity": child}],
        code="export-budget",
    )
    query = EntityQuery(entity, actor)
    with CaptureQueriesContext(connection) as first:
        assert export_cell(query, "company.region", ["تهران"], {}) == "تهران"
    with CaptureQueriesContext(connection) as repeated:
        for _ in range(25):
            assert export_cell(query, "company.region", ["تهران"], {}) == "تهران"
    assert len(first) > 0
    assert len(repeated) == 0
    fresh = EntityQuery(entity, actor)
    with CaptureQueriesContext(connection) as fresh_reads:
        export_cell(fresh, "company.region", ["تهران"], {})
    assert len(fresh_reads) > 0, "A new operation must revalidate relation metadata and access."


def test_query_description_reuse_is_local_and_keeps_capability_validation(engine):
    from rest_framework.exceptions import ValidationError

    workspace, actor, client = engine
    child, _ = make_entity(engine, [{"code": "region", "kind": "short_text", "title": "منطقه"}], code="query-region")
    entity, _ = make_entity(
        engine,
        [{"code": "company", "kind": "relation", "title": "شرکت", "relation_entity": child}],
        code="query-budget",
    )
    query = EntityQuery(entity, actor)
    definition = query.describe("company.region", "filterable")
    definition["title"] = "caller-local title"
    with CaptureQueriesContext(connection) as repeated:
        assert query.describe("company.region", "filterable")["title"] != "caller-local title"
        for _ in range(25):
            query.describe("company.region", "filterable")
    assert len(repeated) == 0
    with pytest.raises(ValidationError):
        query.describe("company.region", "ungranted_capability")


def test_read_query_post_reuses_metadata_but_record_writes_do_not(engine, monkeypatch):
    from plane.app.services.entity_schema import schema_request_cache
    from plane.app.views.workspace import entity as entity_views
    from .test_entity_engine import endpoint

    workspace, actor, client = engine
    entity, _ = make_entity(engine, code="post-cache-scope")
    original_execute = EntityQuery.execute
    original_save = entity_views.save_record
    observed = []

    def execute(query, *args, **kwargs):
        observed.append(("query", isinstance(schema_request_cache.get(), dict)))
        return original_execute(query, *args, **kwargs)

    def save(*args, **kwargs):
        observed.append(("write", schema_request_cache.get() is None))
        return original_save(*args, **kwargs)

    monkeypatch.setattr(EntityQuery, "execute", execute)
    monkeypatch.setattr(entity_views, "save_record", save)
    read = client.post(
        endpoint(workspace, f"entities/{entity.code}/query/"),
        {
            "definition": {"version": 1, "type": "table", "columns": [{"field": "title", "width": 180}], "sort": []},
        },
        format="json",
    )
    assert read.status_code == 200, read.data
    written = client.post(
        endpoint(workspace, f"entities/{entity.code}/records/"),
        {"values": {"title": "Synthetic record"}},
        format="json",
    )
    assert written.status_code == 201, written.data
    assert observed == [("query", True), ("write", True)]
    assert schema_request_cache.get() is None
