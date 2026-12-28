"""Bounded batch setup; never share mutable record/access decisions across rows."""

from contextlib import contextmanager
from contextvars import ContextVar
from django.db import transaction

activity_batch = ContextVar("ticket_activity_batch", default=None)
ticket_write_metadata = ContextVar("ticket_write_metadata", default=None)


@contextmanager
def ticket_write(source, **metadata):
    token = ticket_write_metadata.set({**(ticket_write_metadata.get() or {}), **metadata, "source": source})
    try:
        yield
    finally:
        ticket_write_metadata.reset(token)


@contextmanager
def ticket_batch():
    from .entity_schema import schema_request_cache

    messages = []
    token = activity_batch.set(messages)
    cache_token = schema_request_cache.set({})
    try:
        yield
        if messages:
            from plane.bgtasks.issue_activities_task import dispatch_issue_activity_batch

            transaction.on_commit(lambda: dispatch_issue_activity_batch.delay(messages), robust=True)
    finally:
        activity_batch.reset(token)
        schema_request_cache.reset(cache_token)


def next_ticket():
    from .entity_schema import schema_request_cache

    cache = schema_request_cache.get()
    if cache is not None:
        # Reuse immutable schema/role snapshots only for this bounded transaction.
        # Status/workflow/ownership checks must see the preceding ticket's writes.
        for key in list(cache):
            if not isinstance(key, tuple) or key[0] not in {"schema", "roles"}:
                cache.pop(key)


def enqueue_issue_activity(payload):
    from plane.bgtasks.issue_activities_task import issue_activity

    messages = activity_batch.get()
    if messages is None:
        transaction.on_commit(lambda: issue_activity.delay(**payload), robust=True)
    else:
        messages.append(payload)
