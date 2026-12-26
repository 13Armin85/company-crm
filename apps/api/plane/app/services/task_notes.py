"""Unread state is computed for an authorized, bounded page, in one query."""

from django.db.models import Exists, OuterRef, Q
from plane.db.models import IssueComment, IssueCommentRead


def unread_notes(issue_ids, user):
    receipts = IssueCommentRead.objects.filter(comment_id=OuterRef("pk"), user=user)
    return IssueComment.objects.filter(issue_id__in=issue_ids, access="INTERNAL").exclude(
        Q(actor=user) | Q(actor__isnull=True, created_by=user)
    ).filter(~Exists(receipts))


def unread_issue_ids(issue_ids, user):
    return set(unread_notes(issue_ids, user).order_by().values_list("issue_id", flat=True).distinct())
