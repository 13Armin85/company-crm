# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Apply explicit project retention rules after rechecking each locked ticket."""

import json
from datetime import timedelta
from uuid import uuid4

from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import Issue, Project, State, WorkflowInstance
from plane.utils.exception_logger import log_exception


@shared_task
def archive_and_close_old_issues():
    return {"archive": archive_old_issues(), "close": close_old_issues()}


def eligible(project, mode, now):
    days = getattr(project, "archive_in" if mode == "archive" else "close_in") * 30
    if days <= 0:
        return Issue.issue_objects.none()
    groups = ["completed", "cancelled"] if mode == "archive" else ["backlog", "unstarted", "started"]
    return (
        Issue.issue_objects.filter(
            workspace_id=project.workspace_id,
            project=project,
            archived_at__isnull=True,
            updated_at__lte=now - timedelta(days=days),
            state__group__in=groups,
        )
        .filter(
            Q(issue_cycle__isnull=True) | Q(issue_cycle__cycle__end_date__lt=now),
            Q(issue_module__isnull=True) | Q(issue_module__module__target_date__lt=now),
        )
        .filter(Q(issue_intake__status__in=[1, -1, 2]) | Q(issue_intake__isnull=True))
        .distinct()
    )


def _apply(mode):
    from plane.app.services.ticket_core import lock_ticket, record
    from plane.app.services.ticket_batch_context import ticket_write
    from plane.app.services.workflow_engine import Conflict

    result = {"changed": 0, "conflicts": 0, "failed": 0, "workflow_skipped": 0}
    run_id = str(uuid4())
    setting = "archive_in" if mode == "archive" else "close_in"
    for project in Project.objects.filter(**{f"{setting}__gt": 0}).iterator(chunk_size=100):
        for identifier in (
            eligible(project, mode, timezone.now()).order_by("id").values_list("id", flat=True).iterator(chunk_size=100)
        ):
            try:
                with (
                    transaction.atomic(),
                    ticket_write(
                        "automation",
                        actor_id=None,
                        job="archive_and_close_old_issues",
                        job_run_id=run_id,
                        reason=f"Explicit project {mode} policy",
                    ),
                ):
                    lock_ticket(project.workspace_id, identifier)
                    # Settings may have been disabled after the job enumerated projects.
                    current_project = Project.objects.select_for_update().get(pk=project.pk)
                    now = timezone.now()
                    issue = (
                        Issue.issue_objects.filter(
                            pk__in=eligible(current_project, mode, now).values("pk"), pk=identifier
                        )
                        .select_for_update(of=("self",))
                        .first()
                    )
                    if issue is None:
                        continue
                    if WorkflowInstance.objects.filter(
                        workspace_id=project.workspace_id, record_id=issue.pk, status="running"
                    ).exists():
                        result["workflow_skipped"] += 1
                        continue
                    if mode == "archive":
                        before, field = issue.archived_at, "archived_at"
                        issue.archived_at = now.date()
                    else:
                        states = State.objects.filter(
                            workspace_id=project.workspace_id, project=project, group__in=["completed", "cancelled"]
                        )
                        state = (
                            states.filter(pk=current_project.default_state_id).first()
                            if current_project.default_state_id
                            else states.filter(group="cancelled").order_by("sequence", "id").first()
                        )
                        if state is None:
                            raise ValidationError(
                                {
                                    "state": "No active terminal state exists in this project for the enabled close policy."
                                }
                            )
                        before, field = str(issue.state_id), "state"
                        issue.state = state
                    issue.save(update_fields=[field, "updated_at"])
                    record(
                        issue,
                        None,
                        f"ticket.auto_{mode}",
                        field=field,
                        before=before,
                        after=str(issue.archived_at if mode == "archive" else issue.state_id),
                        reason=f"Explicit {setting} policy: {getattr(current_project, setting)} months",
                        policy={setting: getattr(current_project, setting)},
                    )
                    body = {
                        field: str(getattr(issue, field + "_id") if field == "state" else issue.archived_at),
                        "automation": True,
                    }
                    activity = dict(
                        type="issue.activity.updated",
                        requested_data=json.dumps(body),
                        actor_id=str(project.created_by_id) if project.created_by_id else None,
                        issue_id=str(issue.id),
                        project_id=str(project.id),
                        current_instance=json.dumps({field: before}, default=str),
                        subscriber=False,
                        epoch=int(now.timestamp()),
                        notification=True,
                    )
                    transaction.on_commit(lambda payload=activity: issue_activity.delay(**payload), robust=True)
                    result["changed"] += 1
            except Conflict:
                result["conflicts"] += 1
            except (ValidationError, Project.DoesNotExist) as exc:
                result["failed"] += 1
                log_exception(exc)
    return result


def archive_old_issues():
    return _apply("archive")


def close_old_issues():
    return _apply("close")
