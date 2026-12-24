"""Opt-in before/after workload against a disposable PostgreSQL test database only.

CRM_RUN_TABLE_LOAD=1 pytest -s .../test_work_table_load.py
The baseline is an explicit Git revision, never an old production connection.
"""

import json
import hashlib
import os
import subprocess
import types
from contextlib import ExitStack, nullcontext
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from time import perf_counter, process_time
from unittest.mock import patch

import pytest
from django.db import connection, connections, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import resolve
from rest_framework.test import APIRequestFactory, force_authenticate

from plane.db.models import Issue, IssueAssignee, IssueActivity, Notification, User
from .test_ticket_five import org, grant

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.contract,
    pytest.mark.skipif(os.environ.get("CRM_RUN_TABLE_LOAD") != "1", reason="Opt-in disposable table load"),
]


def process_resident_bytes():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        size = ctypes.c_size_t

        class MemoryInfo(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                *[
                    (name, size)
                    for name in [
                        "peak",
                        "working",
                        "peak_paged",
                        "paged",
                        "peak_nonpaged",
                        "nonpaged",
                        "pagefile",
                        "peak_pagefile",
                    ]
                ],
            ]

        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        api = ctypes.WinDLL("psapi")
        api.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MemoryInfo), wintypes.DWORD]
        info = MemoryInfo()
        info.cb = ctypes.sizeof(info)
        assert api.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(info), info.cb)
        return info.working
    from pathlib import Path

    return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")


def baseline_functions():
    revision = os.environ.get("CRM_TABLE_BASELINE", "61358fb")
    modules = {}
    for name in ["ticket_core", "work_table_serialization", "leave_requests", "task_visibility", "task_table"]:
        package = "plane.app.views.workspace" if name == "task_table" else "plane.app.services"
        path = "views/workspace" if name == "task_table" else "services"
        source = subprocess.check_output(
            ["git", "-c", "core.fsmonitor=false", "show", f"{revision}:apps/api/plane/app/{path}/{name}.py"],
            encoding="utf-8",
        )
        module = types.ModuleType(f"{package}._table_baseline_{name}")
        module.__package__ = package
        exec(compile(source, f"baseline/{name}.py", "exec"), module.__dict__)
        modules[name] = module
    modules["task_table"].serialize_work_rows = modules["work_table_serialization"].serialize_work_rows
    modules["task_table"].visible_issues = modules["task_visibility"].visible_issues
    return modules


def test_work_table_scale_and_concurrency_before_after(org):
    assert connection.vendor == "postgresql" and "test" in connection.settings_dict["NAME"].lower()
    workspace = org["workspace"]
    for key in ["upper", "manager", "employee"]:
        # Enable the scoped all-work route without granting blanket visibility.
        grant(org[key], "Issue.ViewManagedProjects")
    actors = [org[key] for key in ["admin", "upper", "manager", "employee"]]
    actor_ids = [actor.pk for actor in actors]
    path = f"/api/workspaces/{workspace.slug}/tasks/table/"
    baseline = baseline_functions()

    def request(index, *, detail=False, page_size=25):
        actor_id = actor_ids[index % len(actors)]
        view = "mine" if (index // len(actors)) % 2 else "all"
        started = perf_counter()
        metrics = {"queries": 0, "sql_ms": 0}

        def measure(execute, sql, params, many, context):
            tick = perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                metrics["queries"] += 1
                metrics["sql_ms"] += (perf_counter() - tick) * 1000

        try:
            with transaction.atomic(), connection.execute_wrapper(measure):
                connection.cursor().execute("SET TRANSACTION READ ONLY")
                connection.cursor().execute("SET LOCAL statement_timeout = '30s'")
                actor = User.objects.get(pk=actor_id)
                request = APIRequestFactory().get(
                    path, {"view": view, "tabs": "unified", "include_counts": "false", "page": 1, "page_size": page_size}
                )
                force_authenticate(request, user=actor)
                match = resolve(path)
                with CaptureQueriesContext(connection) if detail else nullcontext([]) as captured:
                    response = match.func(request, *match.args, **match.kwargs)
                    response.render()
                ids = [str(row["item"]["id"]) for row in response.data.get("results", [])]
                assert response.status_code == 200 and ids, "Each role/view must return a populated authorized page"
                result = {
                    "ms": (perf_counter() - started) * 1000,
                    "queries": metrics["queries"],
                    "sql_ms": metrics["sql_ms"],
                    "bytes": len(response.content),
                    "ids": ids,
                    "count": response.data["count"],
                    "digest": hashlib.sha256(
                        json.dumps(response.data, sort_keys=True, default=str).encode()
                    ).hexdigest(),
                    "role": index % len(actors),
                    "view": view,
                    "page_size": page_size,
                }
                if detail:
                    sql = next(
                        q["sql"]
                        for q in captured
                        if q["sql"].startswith("SELECT DISTINCT") and '"issues"' in q["sql"] and f"LIMIT {page_size}" in q["sql"]
                    )
                    with connection.cursor() as cursor:
                        cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
                        payload = cursor.fetchone()[0]
                        plan = (json.loads(payload) if isinstance(payload, str) else payload)[0]

                    def compact(node):
                        return {
                            key: node[key]
                            for key in [
                                "Node Type",
                                "Relation Name",
                                "Index Name",
                                "Actual Rows",
                                "Actual Loops",
                                "Actual Total Time",
                                "Shared Hit Blocks",
                                "Shared Read Blocks",
                            ]
                            if key in node
                        } | {"plans": [compact(child) for child in node.get("Plans", [])]}

                    print(
                        "WORK_TABLE_PAGE_PLAN="
                        + json.dumps(
                            {
                                "role": result["role"],
                                "view": view,
                                "plan": compact(plan["Plan"]),
                                "execution_ms": plan["Execution Time"],
                            }
                        ),
                        flush=True,
                    )
                return result
        finally:
            connections.close_all()

    total = 0
    for scale in [
        int(value) for value in os.environ.get("CRM_TABLE_LOAD_SCALES", "1000,10000,50000,100000").split(",")
    ]:
        while total < scale:
            end = min(scale, total + 2000)
            rows = [
                Issue(
                    workspace=workspace,
                    sequence_id=index + 1,
                    name=f"Synthetic work {index}",
                    status="todo",
                    created_by=actors[index % 4],
                    assignee=actors[(index + 1) % 4],
                )
                for index in range(total, end)
            ]
            Issue.objects.bulk_create(rows, batch_size=1000)
            IssueAssignee.objects.bulk_create(
                [IssueAssignee(workspace=workspace, issue=row, assignee_id=row.assignee_id) for row in rows],
                batch_size=1000,
            )
            IssueActivity.objects.bulk_create(
                [
                    IssueActivity(
                        workspace=workspace,
                        issue=row,
                        field="assignees",
                        old_identifier=actors[(index + 2) % 4].pk,
                        new_identifier=row.assignee_id,
                    )
                    for index, row in enumerate(rows)
                ],
                batch_size=1000,
            )
            Notification.objects.bulk_create(
                [
                    Notification(
                        workspace=workspace,
                        receiver=actors[(index + 3) % 4],
                        entity_name="workspace_task",
                        sender="crm:workspace_task",
                        entity_identifier=row.id,
                        title="Synthetic assignment",
                        data={
                            "issue_activity": {"field": "assignees", "old_identifier": str(actors[(index + 3) % 4].pk)}
                        },
                    )
                    for index, row in enumerate(rows)
                ],
                batch_size=1000,
            )
            total = end
        with connection.cursor() as cursor:
            for table in ["issues", "issue_assignees", "issue_activities", "notifications"]:
                cursor.execute(f"ANALYZE {table}")
        expected = None
        for variant in ["before", "after"]:
            with ExitStack() as stack:
                if variant == "before":
                    for target, name, attribute in [
                        (
                            "plane.app.views.workspace.task_table.TaskTableEndpoint.get",
                            "task_table",
                            "TaskTableEndpoint",
                        ),
                        ("plane.app.services.ticket_core.deadline_badges", "ticket_core", "deadline_badges"),
                        ("plane.app.services.leave_requests.managed_user_ids", "leave_requests", "managed_user_ids"),
                    ]:
                        value = getattr(baseline[name], attribute)
                        stack.enter_context(patch(target, value.get if name == "task_table" else value))
                warm = [request(index, detail=index in {3, 7} and size == 25, page_size=size) for size in [25, 50, 100] for index in range(8)]
                actual = [(row["ids"], row["count"], row["digest"]) for row in warm]
                if expected is None:
                    expected = actual
                else:
                    assert actual == expected, "Visibility IDs, ordering and total counts changed"
                print(
                    "WORK_TABLE_WARM="
                    + json.dumps(
                        {
                            "variant": variant,
                            "records": scale,
                            "samples": [
                                {key: row[key] for key in ["role", "view", "page_size", "ms", "queries", "sql_ms", "bytes", "count"]}
                                for row in warm
                            ],
                        }
                    ),
                    flush=True,
                )
                for users in [
                    int(value) for value in os.environ.get("CRM_TABLE_LOAD_USERS", "10,25,50,100").split(",")
                ]:
                    started = perf_counter()
                    cpu = process_time()
                    with ThreadPoolExecutor(max_workers=users) as pool:
                        samples = list(pool.map(request, range(users)))
                    elapsed = perf_counter() - started
                    timings = sorted(row["ms"] for row in samples)
                    print(
                        "WORK_TABLE_LOAD="
                        + json.dumps(
                            {
                                "variant": variant,
                                "records": scale,
                                "concurrency": users,
                                "p50_ms": round(median(timings), 2),
                                "p95_ms": round(timings[min(len(timings) - 1, int(len(timings) * 0.95))], 2),
                                "p99_ms": round(timings[min(len(timings) - 1, int(len(timings) * 0.99))], 2),
                                "mean_queries": round(sum(row["queries"] for row in samples) / users, 2),
                                "mean_sql_ms": round(sum(row["sql_ms"] for row in samples) / users, 2),
                                "mean_bytes": round(sum(row["bytes"] for row in samples) / users),
                                "requests_per_second": round(users / elapsed, 2),
                                "process_cpu_seconds": round(process_time() - cpu, 2),
                                "process_rss_bytes": process_resident_bytes(),
                                "error_rate": 0,
                                "roles": 4,
                                "views": ["all", "mine"],
                            }
                        ),
                        flush=True,
                    )
