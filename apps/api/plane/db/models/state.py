# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db import models
from django.template.defaultfilters import slugify
from django.db.models import Q

# Module imports
from .project import ProjectBaseModel
from plane.db.mixins import SoftDeletionManager


class StateGroup(models.TextChoices):
    BACKLOG = "backlog", "Backlog"
    UNSTARTED = "unstarted", "Unstarted"
    STARTED = "started", "Started"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"
    TRIAGE = "triage", "Triage"


# Default states
from plane.utils.work_statuses import WORK_STATUSES, STATE_SEMANTICS, known_status_code, STATUS_GROUPS

DEFAULT_STATES = [
    {
        "name": title,
        "color": "#46A758" if group in {"completed", "cancelled"} else "#F59E0B",
        "semantic_code": code,
        "sequence": (index + 1) * 10000,
        "group": group,
        **({"default": True} if index == 0 else {}),
    }
    for index, (code, title, group) in enumerate(WORK_STATUSES)
] + [
    {
        "name": "\u0645\u0646\u062a\u0638\u0631 \u0645\u0634\u062a\u0631\u06cc",
        "color": "#4E5355",
        "sequence": (len(WORK_STATUSES) + 1) * 10000,
        "group": "triage",
        "semantic_code": "awaiting_customer",
    }
]


class StateManager(SoftDeletionManager):
    """Default manager - excludes triage states"""

    def get_queryset(self):
        return super().get_queryset().exclude(group=StateGroup.TRIAGE.value)


class TriageStateManager(SoftDeletionManager):
    """Manager for triage states only"""

    def get_queryset(self):
        return super().get_queryset().filter(group=StateGroup.TRIAGE.value)


class State(ProjectBaseModel):
    name = models.CharField(max_length=255, verbose_name="State Name")
    semantic_code = models.CharField(
        max_length=50, null=True, blank=True, choices=[(code, title) for code, title, _ in STATE_SEMANTICS]
    )
    description = models.TextField(verbose_name="State Description", blank=True)
    color = models.CharField(max_length=255, verbose_name="State Color")
    slug = models.SlugField(max_length=100, blank=True)
    sequence = models.FloatField(default=65535)
    group = models.CharField(
        choices=StateGroup.choices,
        default=StateGroup.BACKLOG,
        max_length=20,
    )
    is_triage = models.BooleanField(default=False)
    default = models.BooleanField(default=False)
    external_source = models.CharField(max_length=255, null=True, blank=True)
    external_id = models.CharField(max_length=255, blank=True, null=True)

    objects = StateManager()
    all_state_objects = models.Manager()
    triage_objects = TriageStateManager()

    def __str__(self):
        """Return name of the state"""
        return f"{self.name} <{self.project.name}>"

    class Meta:
        unique_together = ["name", "project", "deleted_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["name", "project"],
                condition=Q(deleted_at__isnull=True),
                name="state_unique_name_project_when_deleted_at_null",
            )
        ]
        verbose_name = "State"
        verbose_name_plural = "States"
        db_table = "states"
        indexes = [models.Index(fields=["project", "semantic_code"], name="crm_state_semantic_idx")]
        ordering = ("sequence",)

    def save(self, *args, **kwargs):
        if self.deleted_at and not self._state.adding:
            from .issue import Issue

            if Issue.objects.filter(state_id=self.pk).exists():
                from django.core.exceptions import ValidationError

                raise ValidationError("وضعیت دارای تیکت فعال قابل حذف نیست.")
        if self._state.adding and self.semantic_code is None:
            code = known_status_code(self.name)
            if code and STATUS_GROUPS[code] == self.group:
                self.semantic_code = code
        if self.semantic_code and STATUS_GROUPS.get(self.semantic_code) != self.group:
            from django.core.exceptions import ValidationError

            raise ValidationError({"semantic_code": "معنای وضعیت باید با گروه وضعیت سازگار باشد."})
        self.slug = slugify(self.name)
        if self._state.adding:
            # Get the maximum sequence value from the database
            last_id = State.objects.filter(project=self.project).aggregate(largest=models.Max("sequence"))["largest"]
            # if last_id is not None
            if last_id is not None:
                self.sequence = last_id + 15000

        return super().save(*args, **kwargs)
