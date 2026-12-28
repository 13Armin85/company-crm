"""Dashboard access for unit heads and active managerial role holders."""

from plane.db.models import UserOrganizationRole

UNIT_REPORTS_PERMISSION = "Dashboard.UnitReports.View"


def has_manager_role(roles):
    """Only match the manager designation, not words like مدیریت or معاون مدیر."""
    for key, name in roles:
        if key in {"admin", "manager"}:
            return True
        title = name.replace("\u200c", " ").replace("ي", "ی").replace("ك", "ک").strip()
        if not key and (title == "مدیر" or title.startswith("مدیر ")):
            return True
    return False


def active_roles(user, workspace):
    return UserOrganizationRole.objects.filter(
        workspace=workspace,
        user=user,
        is_active=True,
        role__workspace=workspace,
        role__is_active=True,
        role__deleted_at__isnull=True,
    ).values_list("role__system_key", "role__name")


def report_people(viewer, workspace, request):
    from .access_control import has_permission
    from .assistant_policy import personal
    from .report_scope import managed_people

    # A managerial title opens the widget, but only an existing company-wide
    # report grant can expand its data beyond organizational management.
    if personal(viewer, workspace, request):
        return set()
    if has_permission(viewer, workspace, "Report.ViewAll", request=request):
        return None
    return managed_people(viewer.pk, workspace, request)
