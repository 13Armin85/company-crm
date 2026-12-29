# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.db import transaction
from uuid import UUID
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils.html import escape
from rest_framework.exceptions import ValidationError
from rest_framework import status
from rest_framework.response import Response

from plane.app.permissions.crm import require_permission
from plane.app.services.access_control import has_permission
from plane.app.services.task_policy import other_assignees_only
from plane.app.services.task_visibility import visible_issues
from plane.app.serializers import WorkspaceTaskSerializer
from plane.app.services.crm_notifications import notify_workspace_task, task_snapshot
from plane.app.views.base import BaseAPIView
from plane.db.models import Issue, IssueComment, IssueCommentRead, Workspace, WorkspaceTask
from plane.app.services.task_notes import unread_issue_ids, unread_notes


def _note_ids(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 100:
        raise ValidationError({"ids": "بین ۱ تا ۱۰۰ شناسه ارسال کنید."})
    try:
        return {UUID(str(item)) for item in value}
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"ids": "شناسه معتبر نیست."})


class TaskNoteStatusEndpoint(BaseAPIView):
    @require_permission("Issue.View")
    def get(self, request, slug):
        ids = _note_ids(request.query_params.get("ids", "").split(","))
        visible = visible_issues(Issue.objects.filter(workspace__slug=slug, id__in=ids), request.user, slug, request=request)
        authorized = set(visible.values_list("id", flat=True))
        unread = unread_issue_ids(authorized, request.user)
        return Response({"results": {str(identifier): identifier in unread for identifier in authorized}}, headers={"Cache-Control": "private, no-store"})


class TaskNotesReadEndpoint(BaseAPIView):
    @require_permission("Issue.View")
    @transaction.atomic
    def post(self, request, slug, task_id):
        issue = TaskNotesEndpoint()._issue(request, slug, task_id)
        ids = _note_ids(request.data.get("ids"))
        # Acknowledging an old response must never read a newer, unseen note.
        notes = IssueComment.objects.filter(issue=issue, access="INTERNAL", id__in=ids)
        IssueCommentRead.objects.bulk_create([
            IssueCommentRead(comment_id=identifier, user=request.user)
            for identifier in notes.values_list("id", flat=True)
        ], ignore_conflicts=True)
        return Response({"has_unread_notes": unread_notes([issue.id], request.user).exists()})


class TaskNotesEndpoint(BaseAPIView):
    """A shared, server-owned conversation for everyone who has the task."""

    def _issue(self, request, slug, task_id):
        rows = visible_issues(Issue.objects.filter(workspace__slug=slug), request.user, slug, request=request)
        return get_object_or_404(rows, id=task_id)

    @require_permission("Issue.View")
    def get(self, request, slug, task_id):
        issue = self._issue(request, slug, task_id)
        notes = IssueComment.objects.filter(issue=issue, access="INTERNAL").annotate(
            has_receipt=Exists(IssueCommentRead.objects.filter(comment_id=OuterRef("pk"), user=request.user))
        ).select_related("actor").order_by("created_at", "id")
        return Response({"results": [self._payload(note, request.user) for note in notes]}, headers={"Cache-Control": "private, no-store"})

    @require_permission("Issue.View")
    def post(self, request, slug, task_id):
        issue = self._issue(request, slug, task_id)
        body = request.data.get("body")
        if not isinstance(body, str) or not body.strip() or len(body) > 10000:
            raise ValidationError({"body": "متن یادداشت باید بین ۱ تا ۱۰۰۰۰ نویسه باشد."})
        parent_id = request.data.get("parent_id")
        parent = None
        if parent_id:
            parent = get_object_or_404(IssueComment, id=parent_id, issue=issue, access="INTERNAL")
        note = IssueComment(
            workspace=issue.workspace, project=issue.project, issue=issue,
            actor=request.user, created_by=request.user, updated_by=request.user,
            parent=parent, access="INTERNAL", comment_html=f"<p>{escape(body.strip())}</p>",
        )
        note.save(disable_auto_set_user=True)
        return Response(self._payload(note, request.user), status=status.HTTP_201_CREATED)

    @staticmethod
    def _payload(note, user):
        return {
            "id": str(note.id), "body": note.comment_stripped,
            "parent_id": str(note.parent_id) if note.parent_id else None,
            "author": {
                "id": str(note.actor_id) if note.actor_id else "",
                "name": (note.actor.display_name or note.actor.email) if note.actor_id else "سامانه",
            },
            "created_at": note.created_at.isoformat(),
            "is_read": bool(getattr(note, "has_receipt", False) or (note.actor_id or note.created_by_id) == user.id),
        }
from plane.utils.issue_search import search_workspace_tasks


class WorkspaceTaskListEndpoint(BaseAPIView):
    @require_permission("Issue.View")
    def get(self, request, slug):
        tasks = WorkspaceTask.objects.filter(workspace__slug=slug).select_related("assignee", "created_by")
        tasks = visible_issues(tasks, request.user, slug, request=request)
        tasks = search_workspace_tasks(request.query_params.get("search", ""), tasks)
        return Response(WorkspaceTaskSerializer(tasks, many=True).data, status=status.HTTP_200_OK)

    @require_permission("Issue.Create")
    @other_assignees_only(creating=True, assignee_field="assignee_id")
    def post(self, request, slug):
        with transaction.atomic():
            workspace = Workspace.objects.get(slug=slug)
            serializer = WorkspaceTaskSerializer(
                data=request.data,
                context={"workspace_id": workspace.id},
            )
            serializer.is_valid(raise_exception=True)
            serializer.save(workspace=workspace, created_by_id=request.user.id)
            notify_workspace_task(serializer.instance, request.user.id)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class WorkspaceTaskDetailEndpoint(BaseAPIView):
    def _task(self, slug, task_id, lock=False):
        queryset = WorkspaceTask.objects.select_related("assignee", "created_by")
        if lock:
            queryset = queryset.select_for_update(of=("self",))
        return queryset.get(
            workspace__slug=slug,
            id=task_id,
        )

    @require_permission("Issue.View")
    @other_assignees_only()
    @transaction.atomic
    def patch(self, request, slug, task_id):
        task = self._task(slug, task_id, lock=True)
        previous = task_snapshot(task)
        is_admin = has_permission(request.user, slug, "Issue.Edit", request=request)
        requested_fields = set(request.data) - {"revision"}
        if "status" in requested_fields and not has_permission(
            request.user, slug, "Issue.Status.Edit", request=request
        ):
            return Response({"error": "مجوز تغییر وضعیت را ندارید."}, status=403)
        if "assignee_id" in requested_fields and not has_permission(
            request.user, slug, "Issue.Assign", request=request
        ):
            return Response({"error": "Assignment permission is required."}, status=403)
        if not is_admin:
            from plane.app.services.ticket_core import ticket_assigned_to

            if not ticket_assigned_to(task, request.user):
                return Response({"error": "این کار به شما واگذار نشده است."}, status=status.HTTP_403_FORBIDDEN)
            if requested_fields - {"status", "assignee_id"}:
                return Response(
                    {"error": "کاربر عادی فقط می‌تواند وضعیت یا مسئول کار خودش را تغییر دهد."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if "assignee_id" in request.data and str(request.data["assignee_id"]) == str(request.user.id):
                return Response(
                    {"error": "برای انتقال کار، یک عضو دیگر تیم را انتخاب کنید."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if "revision" in request.data and request.data["revision"] != task.revision:
            from plane.app.services.workflow_engine import Conflict

            raise Conflict()
        serializer = WorkspaceTaskSerializer(
            task,
            data=request.data,
            partial=True,
            context={"workspace_id": task.workspace_id},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        notify_workspace_task(serializer.instance, request.user.id, previous)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @require_permission("Issue.Delete")
    def delete(self, request, slug, task_id):
        self._task(slug, task_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
