"""Opt-in sampled timings without collecting SQL, identifiers or request data."""

import logging
from contextlib import ExitStack, contextmanager
from random import random
from time import perf_counter
from uuid import uuid4

from django.conf import settings
from django.db import connections

logger = logging.getLogger("plane.performance")


@contextmanager
def performance_stage(request, name):
    """Fixed technical stage names only, and no clock work when sampling is off."""
    raw = getattr(request, "_request", request)
    stages = getattr(raw, "_crm_performance_stages", None)
    if stages is None:
        yield
        return
    if name not in {"authentication", "permission", "visibility", "filtering", "counts", "pagination", "serialization"}:
        raise ValueError("Unknown performance stage")
    started = perf_counter()
    try:
        yield
    finally:
        stages[name] = stages.get(name, 0) + (perf_counter()-started)*1000


def performance_call(timing_request, name, function, *args, **kwargs):
    with performance_stage(timing_request, name):
        return function(*args, **kwargs)


class PerformanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        sample_rate = getattr(settings, "CRM_PERFORMANCE_SAMPLE_RATE", 0)
        if sample_rate <= 0 or not request.path.startswith("/api/") or random() >= sample_rate:
            return self.get_response(request)
        metrics = {"queries": 0, "sql_ms": 0.0}
        request._crm_performance_stages = {}

        def measure(execute, sql, params, many, context):
            started = perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                metrics["queries"] += 1
                metrics["sql_ms"] += (perf_counter() - started) * 1000

        started = perf_counter()
        with ExitStack() as stack:
            for connection in connections.all():
                stack.enter_context(connection.execute_wrapper(measure))
            response = self.get_response(request)
        duration = (perf_counter() - started) * 1000
        request_id = uuid4().hex
        metrics.update(
            {
                "duration_ms": round(duration, 2),
                "sql_ms": round(metrics["sql_ms"], 2),
                "status": response.status_code,
                "method": request.method,
                "endpoint": getattr(getattr(request, "resolver_match", None), "view_name", "unresolved"),
                "request_id": request_id,
                "response_bytes": None if response.streaming else len(response.content),
                "stages_ms": {name: round(value, 2) for name, value in request._crm_performance_stages.items()},
            }
        )
        logger.info("crm_request_performance", extra={"performance": metrics})
        # Header opt-in is separate because timings can reveal internal workload.
        if getattr(settings, "CRM_PERFORMANCE_HEADERS", False):
            existing = response.get("Server-Timing", "")
            timing = f'app;dur={duration:.2f}, sql;dur={metrics["sql_ms"]:.2f}, queries;desc="{metrics["queries"]}"'
            response["Server-Timing"] = f"{existing}, {timing}" if existing else timing
            response["X-Performance-Request-ID"] = request_id
        return response
