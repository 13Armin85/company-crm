# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.utils import timezone
from django.apps import apps
from django.conf import settings
from django.db import transaction


# Third party imports
from celery import shared_task


@shared_task
@transaction.atomic
def soft_delete_related_objects(app_label, model_name, instance_pk, using=None, expected_deleted_at=None):
    """
    Soft delete related objects for a given model instance
    """
    # Get the model class using app registry
    model_class = apps.get_model(app_label, model_name)

    # Get the instance using all_objects to ensure we can get even if it's already soft deleted
    try:
        if model_class._meta.concrete_model._meta.label_lower == "db.issue":
            from plane.app.services.ticket_core import lock_ticket

            workspace_id = model_class.all_objects.filter(pk=instance_pk).values_list("workspace_id", flat=True).first()
            if workspace_id is not None:
                lock_ticket(workspace_id, instance_pk)
        instance = model_class.all_objects.select_for_update().get(pk=instance_pk)
    except model_class.DoesNotExist:
        return

    if not getattr(instance, "deleted_at", None):
        return  # A restored root must never be deleted again by a stale queued job.
    if expected_deleted_at is not None and instance.deleted_at.isoformat() != expected_deleted_at:
        return  # This is a different deletion generation.

    # Get all related fields that are reverse relationships
    all_related = [
        f for f in instance._meta.get_fields() if (f.one_to_many or f.one_to_one) and f.auto_created and not f.concrete
    ]

    # Handle each related field
    for relation in all_related:
        related_name = relation.get_accessor_name()

        # Skip if the relation doesn't exist
        if not hasattr(instance, related_name):
            continue

        # Get the on_delete behavior name
        on_delete_name = relation.on_delete.__name__ if hasattr(relation.on_delete, "__name__") else ""

        if on_delete_name != "CASCADE":
            # Keep protected records and nullable audit/history references intact.
            continue
        else:
            # Handle CASCADE and other delete behaviors
            try:
                if relation.one_to_one:
                    # Handle OneToOne relationships
                    related_obj = getattr(instance, related_name, None)
                    if related_obj:
                        if hasattr(related_obj, "deleted_at"):
                            if not related_obj.deleted_at:
                                related_obj.deleted_at = timezone.now()
                                related_obj.save()
                                # Recursively handle related objects
                                soft_delete_related_objects(
                                    related_obj._meta.app_label,
                                    related_obj._meta.model_name,
                                    related_obj.pk,
                                    using,
                                )
                else:
                    # Handle other relationships
                    related_queryset = getattr(instance, related_name)(manager="objects").all()

                    for related_obj in related_queryset:
                        if hasattr(related_obj, "deleted_at"):
                            if not related_obj.deleted_at:
                                related_obj.deleted_at = timezone.now()
                                related_obj.save()
                                # Recursively handle related objects
                                soft_delete_related_objects(
                                    related_obj._meta.app_label,
                                    related_obj._meta.model_name,
                                    related_obj.pk,
                                    using,
                                )
            except Exception as exc:
                from plane.utils.exception_logger import log_exception

                log_exception(exc)
                raise


def _purge_is_safe(collector):
    """Never cascade a retention purge into live records or append-only history."""

    def protected(model, rows):
        name = model._meta.model_name
        if any(part in name for part in ("event", "activity", "history", "decision")):
            return rows.exists() if hasattr(rows, "exists") else bool(rows)
        has_deleted_at = any(field.name == "deleted_at" for field in model._meta.fields)
        if not has_deleted_at:
            return False
        return (
            rows.filter(deleted_at__isnull=True).exists()
            if hasattr(rows, "filter")
            else any(row.deleted_at is None for row in rows)
        )

    return not any(protected(model, rows) for model, rows in collector.data.items()) and not any(
        protected(rows.model, rows) for rows in collector.fast_deletes
    )


@shared_task
def hard_delete():
    from django.db.models.deletion import Collector, ProtectedError, RestrictedError
    from plane.app.services.workflow_engine import Conflict
    import logging

    logger = logging.getLogger(__name__)
    cutoff = timezone.now() - timezone.timedelta(days=settings.HARD_DELETE_AFTER_DAYS)
    result = {"purged": 0, "retained": 0, "conflicts": 0}
    for model in apps.get_models():
        if model._meta.proxy or not any(field.name == "deleted_at" for field in model._meta.fields):
            continue
        for identifier in (
            model._base_manager.filter(deleted_at__lt=cutoff)
            .order_by("pk")
            .values_list("pk", flat=True)
            .iterator(chunk_size=100)
        ):
            try:
                with transaction.atomic():
                    if model._meta.label_lower == "db.issue":
                        from plane.app.services.ticket_core import lock_ticket

                        workspace_id = (
                            model._base_manager.filter(pk=identifier).values_list("workspace_id", flat=True).first()
                        )
                        if workspace_id:
                            lock_ticket(workspace_id, identifier)
                    row = model._base_manager.select_for_update().filter(pk=identifier, deleted_at__lt=cutoff).first()
                    if row is None:
                        continue
                    collector = Collector(using=row._state.db)
                    collector.collect([row])
                    if not _purge_is_safe(collector):
                        result["retained"] += 1
                        continue
                    deleted, _ = collector.delete()
                    result["purged"] += deleted
                    logger.info(
                        "Retention purge completed",
                        extra={
                            "model": model._meta.label_lower,
                            "record_id": str(identifier),
                            "source": "automation",
                            "reason": "expired_soft_delete",
                            "deleted_count": deleted,
                        },
                    )
            except (ProtectedError, RestrictedError):
                result["retained"] += 1
            except Conflict:
                result["conflicts"] += 1
    return result
