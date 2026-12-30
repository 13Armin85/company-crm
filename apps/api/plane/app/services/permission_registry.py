"""Developer-owned CRM permission catalog. Codes are a stable public contract."""

from crum import get_current_user
from django.db import transaction
from django.utils import timezone

# category, localized title, actions, delegatable actions
DEFINITIONS = (
    ("User", "کاربران / اعضای تیم", ("View", "Create", "Edit", "Delete", "ChangePassword", "Role.Assign"), ("View",)),
    ("Role", "نقش‌ها", ("View", "Create", "Edit", "Delete", "Disable", "Permission.Assign"), ()),
    ("Permission", "فهرست مجوزها", ("View",), ()),
    (
        "OrganizationUnit",
        "ساختار سازمانی",
        ("View", "Create", "Edit", "Delete", "Disable", "Member.Manage", "Manager.Assign", "Delegate.Manage"),
        ("View",),
    ),
    ("Access", "دسترسی کاربران", ("UserException.View", "UserException.Manage", "EffectivePermission.View", "Audit.View"), ()),
    ("Absence", "عدم حضور", ("View", "Create", "Edit", "End", "ManageAll"), ("View", "Create", "Edit", "End")),
    (
        "Referral",
        "ارجاع",
        ("View", "Create", "Approve", "Delete", "External.Send"),
        ("View", "Create", "Approve", "Delete", "External.Send"),
    ),
    ("Project", "پروژه‌ها", ("View", "ViewAll", "Create", "Edit", "Delete", "Member.Manage"), ("View",)),
    (
        "Issue",
        "کارها",
        ("View", "ViewAll", "ViewUnprojected", "ViewManagedProjects", "Create", "Edit", "Delete", "Status.Edit", "Assign"),
        ("View", "Create", "Edit", "Status.Edit", "Assign"),
    ),
    (
        "Routing",
        "مسیریابی",
        ("View", "Manage", "Route", "Queue.View", "Queue.ViewAll", "Queue.Claim"),
        (),
    ),
    ("Workspace", "شرکت", ("Edit",), ()),
    ("Bale", "بازوی بله", ("Connect", "Manage"), ()),
    ("EntityType", "موجودیت‌ها", ("View", "Create", "Edit", "Delete"), ()),
    ("Lookup", "لیست‌های پایه", ("View", "Create", "Edit", "Delete"), ()),
    ("Field", "کتابخانه فیلدها", ("View", "Create", "Edit", "Delete"), ()),
    ("FormLayout", "فرم‌ساز", ("Edit", "Publish"), ()),
    ("Config", "پیکربندی موتور", ("Export", "Import"), ()),
    ("View", "نماها", ("Create.Personal", "Create.Shared", "Manage.All"), ()),
    ("ConditionalFormat", "رنگ‌بندی شرطی", ("Edit",), ()),
    ("Export", "خروجی داده", ("Data",), ()),
)
ACTION_NAMES = {
    "Audit.View": "مشاهدهٔ لاگ تغییرات دسترسی",
    "ViewManagedProjects": "مشاهدهٔ کارهای پروژه‌های تحت مسئولیت",
    "ViewUnprojected": "مشاهدهٔ تیکت‌های بدون پروژه",
    "Create.Personal": "ساخت نمای شخصی",
    "Create.Shared": "ساخت نمای اشتراکی",
    "Manage.All": "مدیریت همه نماها",
    "Data": "دریافت خروجی داده",
    "Publish": "انتشار",
    "Export": "خروجی پیکربندی",
    "Import": "ورود پیکربندی",
    "View": "مشاهده",
    "ViewAll": "مشاهده همه",
    "Create": "ایجاد",
    "Edit": "ویرایش",
    "Delete": "حذف",
    "Disable": "غیرفعال کردن",
    "ChangePassword": "تغییر رمز عبور",
    "Role.Assign": "تخصیص نقش",
    "Permission.Assign": "تخصیص مجوز",
    "Member.Manage": "مدیریت اعضا",
    "Manager.Assign": "تعیین مدیر",
    "Delegate.Manage": "مدیریت جانشینان",
    "UserException.View": "مشاهده استثناها",
    "UserException.Manage": "مدیریت استثناها",
    "EffectivePermission.View": "مشاهده دسترسی مؤثر",
    "End": "پایان",
    "ManageAll": "مدیریت همه",
    "Approve": "تأیید",
    "External.Send": "ارسال بیرونی",
    "Status.Edit": "تغییر وضعیت",
    "Assign": "انتقال",
    "Manage": "مدیریت",
    "Connect": "اتصال حساب خود",
    "Route": "ارجاع",
    "Queue.View": "مشاهده صف",
    "Queue.ViewAll": "مشاهده همه صف‌ها",
    "Queue.Claim": "دریافت از صف",
}
PERMISSION_REGISTRY = {
    f"{category}.{action}": {
        "name": f"{title}: {ACTION_NAMES[action]}",
        "description": f"مجوز {ACTION_NAMES[action]} در بخش {title}",
        "category": category,
        "is_delegatable": action in delegatable,
        "is_active": True,
    }
    for category, title, actions, delegatable in DEFINITIONS
    for action in actions
}
MEMBER_PERMISSIONS = {
    "View.Create.Personal",
    "Project.View",
    "Issue.View",
    "Issue.Status.Edit",
    "Issue.Assign",
    "Referral.View",
    "Bale.Connect",
}

PERMISSION_REGISTRY["Issue.ViewAll"].update(
    name="کارها: مشاهدهٔ همهٔ تیکت‌های پروژه‌ها",
    description="مشاهدهٔ تیکت‌های تمام پروژه‌ها؛ مشاهدهٔ تیکت‌های بدون پروژهٔ دیگران مجوز جداگانه دارد.",
)
PERMISSION_REGISTRY["Issue.ViewUnprojected"].update(
    description="مشاهدهٔ تیکت‌های بدون پروژهٔ همهٔ کاربران؛ این مجوز دسترسی به پروژه‌ها یا ویرایش تیکت را اضافه نمی‌کند.",
)

TICKET_SIX_PERMISSIONS = {
    "View.Personal.Create": "ساخت جدول شخصی",
    "View.Personal.Share": "اشتراک‌گذاری جدول شخصی",
    "View.Official.Manage": "مدیریت جدول رسمی",
    "UniqueRule.Manage": "مدیریت قاعده یکتایی",
    "NumberingRule.Manage": "مدیریت شماره‌گذاری خودکار",
    "Relation.View": "مشاهده ارتباط‌ها",
    "Page.Record.ViewAll": "مشاهده همه داده‌های صفحات سفارشی",
    "FormDesigner.Access": "دسترسی کامل به طراحی فرم‌ها و جدول‌ها",
    "Relation.Create": "ایجاد ارتباط",
    "Relation.Edit": "ویرایش ارتباط",
    "Relation.Delete": "حذف ارتباط",
    "FormDesigner.View": "مشاهده فرم‌ساز",
    "FormDesigner.Publish": "ویرایش و انتشار فرم",
}
PERMISSION_REGISTRY.update(
    {
        code: {
            "name": title,
            "description": title,
            "category": code.split(".")[0],
            "is_delegatable": False,
            "is_active": True,
        }
        for code, title in TICKET_SIX_PERMISSIONS.items()
    }
)
MEMBER_PERMISSIONS.add("View.Personal.Create")

TICKET_SEVEN_PERMISSIONS = {
    "Dashboard.Personal.Manage": "ساخت و ویرایش داشبورد شخصی",
    "Dashboard.Default.Manage": "مدیریت داشبورد پیش‌فرض نقش‌ها",
    "Dashboard.Share": "اشتراک‌گذاری تب داشبورد",
    "Dashboard.Team.View": "مشاهده تب تیم من",
    "Dashboard.Team.Rules": "مدیریت قواعد رنگ‌بندی کارت‌ها",
    "Dashboard.Team.Assign": "ارجاع از روی کارت تیم",
    "Dashboard.Team.Remind": "ارسال یادآور به اعضای تیم",
}
PERMISSION_REGISTRY.update(
    {
        code: {"name": title, "description": title, "category": "Dashboard", "is_delegatable": False, "is_active": True}
        for code, title in TICKET_SEVEN_PERMISSIONS.items()
    }
)
MEMBER_PERMISSIONS.add("Dashboard.Personal.Manage")

WORK_CALENDAR_PERMISSIONS = {
    "WorkSchedule.ViewOwn": "مشاهده برنامه کاری خود",
    "WorkSchedule.EditOwn": "ویرایش برنامه کاری خود",
    "WorkSchedule.ViewTeam": "مشاهده برنامه کاری زیرمجموعه مستقیم",
    "WorkSchedule.EditTeam": "ویرایش برنامه کاری زیرمجموعه مستقیم",
    "WorkSchedule.ViewHierarchy": "مشاهده برنامه کاری زیرمجموعه‌های غیرمستقیم",
    "WorkSchedule.EditPast": "ثبت تغییر برنامه کاری با تاریخ گذشته",
    "WorkSchedule.ManageDefaults": "مدیریت برنامه کاری پیش‌فرض شرکت و واحدها",
    "WorkCalendar.Holiday.Manage": "مدیریت تعطیلات تقویم مشترک",
}
PERMISSION_REGISTRY.update(
    {
        code: {
            "name": title,
            "description": title,
            "category": code.split(".")[0],
            "is_delegatable": False,
            "is_active": True,
        }
        for code, title in WORK_CALENDAR_PERMISSIONS.items()
    }
)
WORK_CALENDAR_MEMBER_PERMISSIONS = {"WorkSchedule.ViewOwn"}
MEMBER_PERMISSIONS.update(WORK_CALENDAR_MEMBER_PERMISSIONS)

WORKFLOW_PERMISSIONS = {
    "Workflow.View": "مشاهده گردش‌کار",
    "Workflow.Design": "طراحی و ویرایش پیش‌نویس گردش‌کار",
    "Workflow.Publish": "انتشار نسخه گردش‌کار",
    "Workflow.Reassign": "ارجاع مدیریتی مرحله گردش‌کار",
    "Workflow.Migrate": "انتقال فرایند فعال به نسخه دیگر",
    "Workflow.ViewAll": "مشاهده همه فرایندهای گردش‌کار",
}
PERMISSION_REGISTRY.update(
    {
        code: {"name": title, "description": title, "category": "Workflow", "is_delegatable": False, "is_active": True}
        for code, title in WORKFLOW_PERMISSIONS.items()
    }
)
WORKFLOW_MEMBER_PERMISSIONS = {"Workflow.View"}
MEMBER_PERMISSIONS.update(WORKFLOW_MEMBER_PERMISSIONS)

# Ticket 5: only the target-duration code is new; routing/queue reuse Routing.*.
TICKET_PERMISSIONS = {
    "Ticket.TargetSet": "تعیین، افزایش و کاهش مهلت تیکت",
    "Ticket.Extension.Review": "دریافت، مشاهده و بررسی درخواست‌های افزایش مهلت تیکت",
}
EXPLICIT_ROUTING_PERMISSIONS = frozenset({"Ticket.Extension.Review"})
PERMISSION_REGISTRY.update(
    {
        code: {"name": title, "description": title, "category": "Ticket", "is_delegatable": False, "is_active": True}
        for code, title in TICKET_PERMISSIONS.items()
    }
)

# Ticket 6: leave requests, Word templates and signature images. Approvals use the workflow engine.
LEAVE_PERMISSIONS = {
    "LeaveRequest.Create": "ثبت درخواست مرخصی برای خود",
    "LeaveRequest.ViewAll": "مشاهده همه درخواست‌های مرخصی",
    "LeaveTemplate.Manage": "مدیریت قالب Word درخواست مرخصی",
    "Signature.Manage": "بارگذاری و مدیریت تصویر امضای کاربران",
}
PERMISSION_REGISTRY.update(
    {
        code: {
            "name": title,
            "description": title,
            "category": code.split(".")[0],
            "is_delegatable": False,
            "is_active": True,
        }
        for code, title in LEAVE_PERMISSIONS.items()
    }
)
LEAVE_MEMBER_PERMISSIONS = {"LeaveRequest.Create"}
MEMBER_PERMISSIONS.update(LEAVE_MEMBER_PERMISSIONS)


# Ticket 7 (catalog section "درگاه مشتری"): customer portal, triage, replies, quotes and feedback.
PORTAL_PERMISSIONS = {
    "Portal.Account.Manage": "مدیریت حساب‌های درگاه مشتری",
    "Portal.Settings.Manage": "مدیریت تنظیمات درگاه مشتری",
    "Portal.Request.Triage": "تریاژ درخواست‌های درگاه (تأیید، رد، درخواست تکمیل)",
    "Portal.Reply": "پاسخ قابل‌مشاهده برای مشتری",
    "Quote.Manage": "ساخت، ارسال و نسخه‌گذاری برآورد هزینه",
    "Portal.Feedback.View": "مشاهدهٔ بازخورد و امتیاز مشتری",
}
PERMISSION_REGISTRY.update(
    {
        code: {
            "name": title,
            "description": title,
            "category": code.split(".")[0],
            "is_delegatable": False,
            "is_active": True,
        }
        for code, title in PORTAL_PERMISSIONS.items()
    }
)


# Ticket 8 (catalog section "گزارش روزانه و گزارش‌ها"). A "Team"/"ViewAll" code only allows asking for a
# wider report; the people actually shown always come from report_scope (organization + delegation).
REPORT_PERMISSIONS = {
    "DailyReport.Submit": "ثبت گزارش روزانهٔ کار خود",
    "DailyReport.Team.View": "مشاهدهٔ وضعیت گزارش روزانهٔ تیم",
    "DailyReport.Reminder.Manage": "مدیریت یادآوری گزارش روزانه (شرکت و واحد)",
    "Report.View": "مشاهدهٔ گزارش‌های پایهٔ خود",
    "Report.Team.View": "مشاهدهٔ گزارش‌های تیم و زیرمجموعه",
    "Report.ViewAll": "مشاهدهٔ گزارش‌های همهٔ افراد شرکت",
    "Report.Build": "ساخت و ذخیرهٔ گزارش",
    "Report.Share": "اشتراک‌گذاری گزارش ذخیره‌شده با نقش یا واحد",
    "Report.Export": "دریافت خروجی CSV/Excel گزارش",
    "Assistant.View": "مشاهدهٔ جست و جوی هوشمند",
    "Assistant.Insight.View": "مشاهدهٔ پیشنهادهای جست و جوی هوشمند",
}
PERMISSION_REGISTRY.update(
    {
        code: {
            "name": title,
            "description": title,
            "category": code.split(".")[0],
            "is_delegatable": False,
            "is_active": True,
        }
        for code, title in REPORT_PERMISSIONS.items()
    }
)
REPORT_MEMBER_PERMISSIONS = {"DailyReport.Submit"}
MEMBER_PERMISSIONS.update(REPORT_MEMBER_PERMISSIONS)

# Routing configuration and access history are restricted to the built-in administrator.
# Referring a visible ticket is an assignable action, not routing administration.
# Report permissions are evaluated against explicit grants and report_scope:
# personal access never grants the team's data, and team access is limited to
# the viewer's organization scope, as required by the support workflow ticket.
ADMIN_ONLY_PERMISSIONS = frozenset(
    code for code in PERMISSION_REGISTRY
    if code.startswith("Routing.")
    and code not in {"Routing.Route", "Routing.Queue.View", "Routing.Queue.Claim"}
) | {"Access.Audit.View"}

DESIGNER_PERMISSIONS = frozenset(
    code for code in PERMISSION_REGISTRY
    if code.startswith((
        "EntityType.", "Field.", "Lookup.", "FormLayout.", "FormDesigner.",
        "Relation.", "UniqueRule.", "NumberingRule.", "ConditionalFormat.",
    )) and code != "FormDesigner.Access"
) | {"View.Official.Manage", "View.Manage.All", "Workflow.Design"}


def page_permission_registry(workspace):
    """Three independent data capabilities for each custom page."""
    from plane.db.models import EntityType

    permissions = {}
    for page in EntityType.objects.filter(workspace=workspace, adapter="", parent__isnull=True, is_active=True):
        for action, title in (("View", "مشاهده داده‌ها"), ("Edit", "ایجاد و ویرایش داده"), ("Delete", "حذف داده")):
            code = f"Page.{page.code}.{action}"
            name = f"{title} در صفحهٔ {page.title}"
            permissions[code] = {
                "name": name[:150], "description": name, "category": f"صفحهٔ {page.title}"[:80],
                "is_delegatable": False, "is_active": True,
            }
    return permissions


def permission_registry(workspace):
    return {**PERMISSION_REGISTRY, **page_permission_registry(workspace)}


def sync_page_permissions(workspace):
    """Expose custom page capabilities without rewriting existing grants or catalog rows."""
    from plane.db.models import OrganizationPermission

    definitions = page_permission_registry(workspace)
    existing = set(OrganizationPermission.objects.filter(workspace=workspace, code__in=definitions).values_list("code", flat=True))
    OrganizationPermission.objects.bulk_create(
        [OrganizationPermission(workspace=workspace, code=code, **details) for code, details in definitions.items() if code not in existing],
        ignore_conflicts=True,
    )


@transaction.atomic
def sync_permission_catalog(workspace):
    from plane.db.models import OrganizationPermission, Workspace

    # Serialize catalog/bootstrap updates without one SELECT + UPDATE per code.
    Workspace.objects.select_for_update().get(pk=workspace.pk)
    existing = {row.code: row for row in OrganizationPermission.objects.filter(workspace=workspace)}
    actor = get_current_user()
    actor_id = actor.pk if actor is not None and not actor.is_anonymous else None
    now = timezone.now()
    created, changed = [], []
    fields = ("name", "description", "category", "is_delegatable", "is_active")
    registry = permission_registry(workspace)
    for code, defaults in registry.items():
        row = existing.get(code)
        if row is None:
            created.append(OrganizationPermission(workspace=workspace, code=code, created_by_id=actor_id, **defaults))
        elif any(getattr(row, key) != defaults[key] for key in fields):
            for key in fields:
                setattr(row, key, defaults[key])
            row.updated_at, row.updated_by_id = now, actor_id
            changed.append(row)
    OrganizationPermission.objects.bulk_create(created, batch_size=500)
    OrganizationPermission.objects.bulk_update(changed, [*fields, "updated_at", "updated_by"], batch_size=500)
    # Preserve historical definitions and assignments, but unknown codes grant nothing.
    OrganizationPermission.objects.filter(workspace=workspace, is_active=True).exclude(
        code__in=registry
    ).update(is_active=False, updated_at=now, updated_by_id=actor_id)


@transaction.atomic
def bootstrap_workspace_access(workspace):
    """Idempotent explicit bootstrap; never called by the permission evaluator."""
    from plane.db.models import OrganizationRole, RolePermission, UserOrganizationRole, WorkspaceMember

    sync_permission_catalog(workspace)
    for key, name, codes in (("admin", "مدیر", set(PERMISSION_REGISTRY) - EXPLICIT_ROUTING_PERMISSIONS), ("member", "عضو", MEMBER_PERMISSIONS)):
        role = OrganizationRole.objects.filter(workspace=workspace, system_key=key).first()
        created = role is None
        if created:
            # Preserve a custom role's name and grants if it uses a default name.
            default_name = (
                name
                if not OrganizationRole.objects.filter(workspace=workspace, name=name).exists()
                else f"{name} (پیش‌فرض)"
            )
            suffix = 2
            while OrganizationRole.objects.filter(workspace=workspace, name=default_name).exists():
                default_name = f"{name} (پیش‌فرض {suffix})"
                suffix += 1
            role = OrganizationRole.objects.create(workspace=workspace, system_key=key, name=default_name)
        if created:
            actor = get_current_user()
            actor_id = actor.pk if actor is not None and not actor.is_anonymous else None
            RolePermission.objects.bulk_create(
                [
                    RolePermission(role=role, permission=permission, created_by_id=actor_id)
                    for permission in workspace.organization_permissions.filter(code__in=codes)
                ],
                batch_size=500,
            )
    roles = {role.system_key: role for role in workspace.organization_roles.filter(system_key__in=["admin", "member"])}
    for membership in WorkspaceMember.objects.filter(workspace=workspace, is_active=True):
        # Only initialize users who have no CRM assignments; do not undo deliberate changes.
        if not UserOrganizationRole.objects.filter(workspace=workspace, user_id=membership.member_id).exists():
            UserOrganizationRole.objects.get_or_create(
                workspace=workspace,
                user_id=membership.member_id,
                role=roles["admin" if membership.role == 20 else "member"],
            )


def initialize_bulk_memberships(memberships):
    """Bulk insert bypasses signals: initialize new CRM assignments explicitly."""
    from plane.db.models import OrganizationRole, UserOrganizationRole

    for membership in memberships:
        if (
            membership.is_active
            and not UserOrganizationRole.objects.filter(
                workspace_id=membership.workspace_id, user_id=membership.member_id
            ).exists()
        ):
            role = OrganizationRole.objects.filter(
                workspace_id=membership.workspace_id,
                system_key="admin" if membership.role == 20 else "member",
                is_active=True,
            ).first()
            if role:
                UserOrganizationRole.objects.get_or_create(
                    workspace_id=membership.workspace_id, user_id=membership.member_id, role=role
                )
