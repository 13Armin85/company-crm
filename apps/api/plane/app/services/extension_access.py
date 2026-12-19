"""Explicit permission grants route extension requests; titles and rank never do."""

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from plane.db.models import User, UserOrganizationRole, UserPermissionException, WorkspaceMember

REVIEW_PERMISSION = "Ticket.Extension.Review"


def reviewers(workspace, now=None):
    now = now or timezone.now()
    grants = UserOrganizationRole.objects.filter(
        workspace=workspace, user_id=OuterRef("pk"), is_active=True,
        role__workspace=workspace, role__is_active=True,
        role__role_permissions__permission__workspace=workspace,
        role__role_permissions__permission__code=REVIEW_PERMISSION,
        role__role_permissions__permission__is_active=True,
        role__role_permissions__deleted_at__isnull=True,
        role__role_permissions__permission__deleted_at__isnull=True,
        role__deleted_at__isnull=True,
    )
    exceptions = UserPermissionException.objects.filter(
        workspace=workspace, user_id=OuterRef("pk"), is_active=True,
        permission__workspace=workspace, permission__code=REVIEW_PERMISSION,
        permission__is_active=True, permission__deleted_at__isnull=True,
    ).filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now)).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
    return User.objects.filter(
        is_active=True, is_bot=False,
        id__in=WorkspaceMember.objects.filter(workspace=workspace, is_active=True).values("member_id"),
    ).filter(Exists(grants) | Exists(exceptions.filter(effect="ALLOW"))).filter(
        ~Exists(exceptions.filter(effect="DENY")),
    ).order_by("display_name", "id")


def can_review(actor, workspace, *, excluded_ids=(), now=None):
    return bool(actor and getattr(actor, "is_authenticated", False) and actor.id not in set(excluded_ids) and reviewers(workspace, now).filter(id=actor.id).exists())


def selected_reviewers(workspace, actor, values, *, excluded_ids=(), now=None):
    from .access_mutations import normalize_ids
    from django.core.exceptions import ValidationError as DjangoValidationError

    try:
        ids = normalize_ids(values, "recipient_ids")
    except DjangoValidationError as exc:
        raise ValidationError(exc.message_dict)
    if not ids or len(ids) > 50:
        raise ValidationError({"recipient_ids": "حداقل یک بررسی‌کننده و حداکثر ۵۰ نفر انتخاب کنید."})
    users = list(reviewers(workspace, now).filter(id__in=ids).exclude(id__in={actor.id, *excluded_ids}))
    if len(users) != len(ids):
        raise ValidationError({"recipient_ids": "گیرنده باید مجوز بررسی درخواست افزایش مهلت داشته باشد و درخواست‌کننده یا مسئول همین تیکت نباشد."})
    return users
