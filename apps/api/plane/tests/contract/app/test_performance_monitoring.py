from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.db import connection
from django.http import HttpResponse, StreamingHttpResponse
from django.test import RequestFactory, override_settings

from plane.middleware.performance import PerformanceMiddleware
from plane.middleware.performance import performance_stage

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@override_settings(CRM_PERFORMANCE_SAMPLE_RATE=1, CRM_PERFORMANCE_HEADERS=True)
def test_sampled_timing_counts_queries_without_logging_private_data():
    request = RequestFactory().get("/api/workspaces/private-customer/tasks/?token=secret", HTTP_COOKIE="session=secret")
    request.resolver_match = SimpleNamespace(view_name="task-table")

    def respond(request):
        with connection.cursor() as cursor:
            cursor.execute("SELECT %s", ["private-value"])
        return HttpResponse("private response")

    with patch("plane.middleware.performance.logger.info") as log:
        response = PerformanceMiddleware(respond)(request)
    metrics = log.call_args.kwargs["extra"]["performance"]
    assert metrics["queries"] == 1 and metrics["endpoint"] == "task-table"
    assert metrics["response_bytes"] == len(b"private response")
    assert 'queries;desc="1"' in response["Server-Timing"]
    assert not any(word in repr(metrics) for word in ("secret", "private", "SELECT", "session"))
    assert "sql" not in metrics and metrics["sql_ms"] >= 0


@override_settings(CRM_PERFORMANCE_SAMPLE_RATE=0)
def test_disabled_monitoring_has_no_sql_wrapper_or_logging():
    response = HttpResponse("ok")
    with patch("plane.middleware.performance.connections.all") as databases:
        with patch("plane.middleware.performance.logger.info") as log:
            result = PerformanceMiddleware(lambda request: response)(RequestFactory().get("/api/test/"))
    assert result is response
    databases.assert_not_called()
    log.assert_not_called()


@override_settings(CRM_PERFORMANCE_SAMPLE_RATE=1, CRM_PERFORMANCE_HEADERS=False)
def test_monitoring_does_not_consume_exports_or_expose_headers():
    response = StreamingHttpResponse(iter([b"private export"]))
    with patch("plane.middleware.performance.logger.info") as log:
        result = PerformanceMiddleware(lambda request: response)(RequestFactory().get("/api/export/"))
    assert "Server-Timing" not in result
    assert log.call_args.kwargs["extra"]["performance"]["response_bytes"] is None
    assert b"".join(result.streaming_content) == b"private export"


@override_settings(CRM_PERFORMANCE_SAMPLE_RATE=1, CRM_PERFORMANCE_HEADERS=False)
def test_fixed_stage_metrics_work_through_a_drf_request_without_private_values():
    from rest_framework.request import Request
    def respond(raw):
        with performance_stage(Request(raw), "serialization"):
            return HttpResponse("ok")
    with patch("plane.middleware.performance.logger.info") as log:
        PerformanceMiddleware(respond)(RequestFactory().get('/api/test/'))
    metrics = log.call_args.kwargs['extra']['performance']
    assert set(metrics['stages_ms']) == {'serialization'}
    assert metrics['stages_ms']['serialization'] >= 0
