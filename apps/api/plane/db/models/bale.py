"""Metadata for the optional Bale channel. Business records belong to existing models."""
from django.conf import settings
from django.db import models
from django.utils import timezone


class BaleWorkspace(models.Model):
    workspace = models.OneToOneField("db.Workspace", on_delete=models.CASCADE)
    enabled = models.BooleanField(default=False)
    share_details = models.BooleanField(default=False)


class BaleAccount(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    sender_id = models.BigIntegerField(unique=True)
    chat_id = models.BigIntegerField(unique=True)
    active_workspace = models.ForeignKey("db.Workspace", null=True, on_delete=models.SET_NULL)
    last_seen_at = models.DateTimeField(null=True)


class BaleBinding(models.Model):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE)
    account = models.ForeignKey(BaleAccount, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    active = models.BooleanField(default=True)
    notifications = models.BooleanField(default=False)
    linked_at = models.DateTimeField(default=timezone.now)
    notify_from = models.DateTimeField(default=timezone.now)
    last_reconciled_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "user"], name="bale_binding_workspace_user"),
            models.UniqueConstraint(fields=["workspace", "account"], name="bale_binding_workspace_account"),
        ]


class BaleChallenge(models.Model):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField(db_index=True)
    sender_id = models.BigIntegerField(null=True)
    chat_id = models.BigIntegerField(null=True)
    label = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "user"], name="bale_challenge_workspace_user")]


class BaleThrottle(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    expires_at = models.DateTimeField(db_index=True)
    count = models.PositiveSmallIntegerField(default=0)


class BaleConversation(models.Model):
    account = models.OneToOneField(BaleAccount, on_delete=models.CASCADE)
    binding = models.ForeignKey(BaleBinding, on_delete=models.CASCADE)
    expires_at = models.DateTimeField(db_index=True)
    state = models.JSONField(default=dict)


class BaleCursor(models.Model):
    name = models.CharField(max_length=32, primary_key=True)
    provider_id = models.BigIntegerField()
    offset = models.BigIntegerField(default=0)
    last_success_at = models.DateTimeField(null=True)
    delivery_paused_until = models.DateTimeField(null=True)


class BaleInbox(models.Model):
    update_id = models.BigIntegerField(unique=True)
    chat_id = models.BigIntegerField(null=True)
    sender_id = models.BigIntegerField(null=True)
    payload = models.JSONField(default=dict)
    queued_at = models.DateTimeField(auto_now_add=True)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    processed_at = models.DateTimeField(null=True, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=32, blank=True)

    class Meta:
        indexes = [models.Index(fields=["chat_id", "processed_at", "update_id"], name="bale_inbox_chat_order")]


class BaleOutbox(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        DELIVERED = "delivered"
        SKIPPED = "skipped"
        DEAD = "dead"

    binding = models.ForeignKey(BaleBinding, null=True, on_delete=models.CASCADE)
    inbox = models.OneToOneField(BaleInbox, null=True, on_delete=models.CASCADE)
    notification = models.ForeignKey("db.Notification", null=True, on_delete=models.CASCADE)
    chat_id = models.BigIntegerField()
    body = models.JSONField(default=dict)
    contains_details = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, db_index=True)
    receipt = models.BigIntegerField(null=True)
    last_error = models.CharField(max_length=32, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["binding", "notification"], name="bale_unique_notification_delivery"),
        ]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="bale_delivery_due")]


class BaleAudit(models.Model):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=48)
    record_id = models.CharField(max_length=64, blank=True)
    update_id = models.BigIntegerField(null=True)
    outcome = models.CharField(max_length=24, default="ok")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
