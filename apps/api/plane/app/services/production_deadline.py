"""Deadline policy follows active production units, including their descendants."""

import re
from uuid import UUID

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from plane.db.models import OrganizationUnit, OrganizationUnitMember, WorkspaceMember


MESSAGE = "برای اعضای واحدهای توسعه و تولید، تعیین مهلت انجام الزامی است."


def production_recipients(workspace, recipients=None):
    identifier = getattr(workspace, "id", workspace)
    try:
        scope = {"workspace_id": UUID(str(identifier))}
    except (ValueError, TypeError, AttributeError):
        scope = {"workspace__slug": identifier}
    units = list(OrganizationUnit.objects.filter(is_active=True, **scope).values("id", "title", "parent_id"))
    production = {
        unit["id"] for unit in units
        if re.search(
            r"(?:^|\W)(?:تولید|توسعه|production|development)(?:$|\W)",
            unit["title"].replace("ي", "ی"), re.IGNORECASE,
        )
    }
    while True:
        expanded = production | {unit["id"] for unit in units if unit["parent_id"] in production}
        if expanded == production:
            break
        production = expanded
    if not production:
        return []
    members = OrganizationUnitMember.objects.filter(unit_id__in=production, is_active=True).values("user_id")
    managers = OrganizationUnit.objects.filter(id__in=production).values("manager_id")
    rows = WorkspaceMember.objects.filter(is_active=True, member__is_active=True, **scope).filter(
        Q(member_id__in=members) | Q(member_id__in=managers)
    )
    if recipients is not None:
        rows = rows.filter(member_id__in=[getattr(user, "id", user) for user in recipients if user])
    return list(rows.order_by().values_list("member_id", flat=True).distinct())


def require_production_deadline(workspace, recipients, *, minutes=None, due_date=None, issue_type=None):
    if minutes and minutes > 0 or due_date or issue_type and issue_type.target_minutes:
        return
    if production_recipients(workspace, recipients):
        raise ValidationError({"target_duration": MESSAGE})
