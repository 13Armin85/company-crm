"""Opt-in synthetic load exercise. Never targets a running CRM or production data.

CRM_RUN_LOAD_TESTS=1 pytest -s .../test_crm_load_performance.py
100 virtual users are queued through 50 connections to leave database headroom.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from time import perf_counter

import pytest
from django.db import connection, connections, transaction
from django.urls import resolve
from rest_framework.test import APIRequestFactory, force_authenticate

from plane.db.models import EntityRecord, User
from .test_entity_engine import make_entity
from .test_ticket_five import org, client_for

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.contract,
    pytest.mark.skipif(os.environ.get("CRM_RUN_LOAD_TESTS") != "1", reason="Opt-in isolated load exercise"),
]


def test_synthetic_record_read_load_for_three_roles(org):
    assert connection.vendor == "postgresql"
    assert "test" in connection.settings_dict["NAME"].lower(), "A disposable test database is required."
    workspace = org["workspace"]
    entity, _ = make_entity((workspace, org["admin"], client_for(org["admin"])), code="load-budget")
    EntityRecord.objects.bulk_create(
        [
            EntityRecord(
                workspace=workspace,
                entity=entity,
                number=f"LOAD-{index}",
                data={"title": f"Synthetic load row {index}"},
                created_by=org["employee"] if index % 2 else org["manager"],
            )
            for index in range(1000)
        ],
        batch_size=500,
    )
    path = f"/api/workspaces/{workspace.slug}/engine/entities/{entity.code}/records/"

    def request(actor_id):
        started = perf_counter()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
                    cursor.execute("SET LOCAL statement_timeout = '15s'")
                actor = User.objects.get(pk=actor_id)
                req = APIRequestFactory().get(path, {"page": 1, "page_size": 25})
                force_authenticate(req, user=actor)
                match = resolve(path)
                response = match.func(req, *match.args, **match.kwargs)
                response.render()
                body = response.data
                row_count = len(body.get("results", [])) if isinstance(body, dict) else len(body)
                return (perf_counter() - started) * 1000, response.status_code, len(response.content), row_count
        finally:
            connections.close_all()

    for role, key in [("administrator", "admin"), ("manager", "manager"), ("member", "employee")]:
        # A separate warm-up is excluded from percentiles.
        warm = request(org[key].id)
        assert warm[1] == 200 and warm[3] > 0, "Each role must read a populated authorized page."
        for users, concurrency in [(10, 10), (25, 25), (50, 50), (100, 50)]:
            started = perf_counter()
            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                samples = list(executor.map(request, [org[key].id] * users))
            elapsed = perf_counter() - started
            timings = sorted(row[0] for row in samples)
            errors = sum(row[1] != 200 for row in samples)
            result = {
                "role": role,
                "records": 1000,
                "virtual_users": users,
                "max_inflight": concurrency,
                "p50_ms": round(median(timings), 2),
                "p95_ms": round(timings[min(len(timings) - 1, int(len(timings) * 0.95))], 2),
                "p99_ms": round(timings[min(len(timings) - 1, int(len(timings) * 0.99))], 2),
                "requests_per_second": round(users / elapsed, 2),
                "error_rate": errors / users,
                "mean_response_bytes": round(sum(row[2] for row in samples) / users),
                "minimum_returned_rows": min(row[3] for row in samples),
            }
            print("CRM_SYNTHETIC_LOAD=" + json.dumps(result), flush=True)
            assert errors == 0
