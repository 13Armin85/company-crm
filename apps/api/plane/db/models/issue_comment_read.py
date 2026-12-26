"""A receipt records a note actually displayed to one user, not a bell dismissal."""

import uuid
from django.conf import settings
from django.db import models


class IssueCommentRead(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    comment = models.ForeignKey("db.IssueComment", on_delete=models.CASCADE, related_name="read_receipts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="note_read_receipts")
    seen_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_issue_comment_reads"
        constraints = [models.UniqueConstraint(fields=["comment", "user"], name="crm_comment_read_unique")]
