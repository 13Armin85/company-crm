"""Team cards with replaceable attendance and in-progress providers."""

from collections import defaultdict
from uuid import UUID
from datetime import time

from django.conf import settings
from django.db.models import Count, Exists, Max, OuterRef, Q, F, Window
from django.db.models.functions import RowNumber
from django.utils import timezone
from django.utils.module_loading import import_string
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import (
    DashboardTeamSettings,
    EntityEvent,
    EntityRecord,
    Issue,
    IssueAssignee,
    Notification,
    OrganizationUnit,
    OrganizationRole,
    OrganizationUnitMember,
    UserAbsence,
    UserOrganizationRole,
    WorkspaceMember,
)
from .access_control import has_permission
from .entity_records import emit_definition


def programming_role_tabs(roles):
    def normalized(value):
        return "".join(value.replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ").split()).replace(
            "مالیواداری", "مالیاداری"
        )

    groups = [
        ("urban", "برنامه نویسان شهرسازی", {"برنامه نویسان شهرسازی", "برنامه نویس شهرسازی"}),
        (
            "finance",
            "برنامه نویسان مالی اداری",
            {
                "برنامه نویسان مالی اداری",
                "برنامه نویسان مالی و اداری",
                "برنامه نویس مالی اداری",
                "برنامه نویس مالی",
                "برنامه نویسان مالی",
            },
        ),
    ]
    rows = list(roles)
    return [{"id": "", "name": "همه", "role_ids": []}] + [
        {
            "id": key,
            "name": name,
            "role_ids": [
                str(row["role_id"])
                for row in rows
                if normalized(row["role__name"]) in {normalized(alias) for alias in aliases}
            ],
        }
        for key, name, aliases in groups
    ]


class AbsencePresenceProvider:
    def status(self, workspace, user_ids, now):
        rows = UserAbsence.objects.filter(
            workspace=workspace,
            user_id__in=user_ids,
            status=UserAbsence.Status.SCHEDULED,
            starts_at__lte=now,
            ends_at__gt=now,
        ).order_by("-starts_at")
        return {
            row.user_id: {"present": False, "label": "غایب", "reason": row.reason, "return_at": row.ends_at.isoformat()}
            for row in rows
        }


class PlaneStartedProvider:
    def is_active(self, issue):
        # Plane's started group includes Review; the project owner confirmed
        # that Review is still work in progress.
        return issue.get("state__group") == "started" or (
            not issue.get("state_id") and issue.get("status") in {"in_progress", "review"}
        )


def presence_provider():
    path = getattr(settings, "DASHBOARD_PRESENCE_PROVIDER", "plane.app.services.dashboard_team.AbsencePresenceProvider")
    return import_string(path)()


def progress_provider():
    path = getattr(settings, "DASHBOARD_PROGRESS_PROVIDER", "plane.app.services.dashboard_team.PlaneStartedProvider")
    return import_string(path)()


def subordinate_units(workspace, manager, include_descendants=False):
    units = list(
        OrganizationUnit.objects.filter(workspace=workspace, is_active=True).values(
            "id", "parent_id", "manager_id", "title"
        )
    )
    direct = {row["id"] for row in units if row["manager_id"] == manager.id}
    visible = set(direct)
    if include_descendants:
        while True:
            added = {row["id"] for row in units if row["parent_id"] in visible}
            if added.issubset(visible):
                break
            visible |= added
    return visible, {row["id"]: row for row in units}


def _rule_value(card, metric):
    return {
        "presence": card["presence"],
        "in_progress": card["in_progress_count"],
        "overdue": card["overdue_count"],
        "inactive_hours": card["inactive_hours"],
        "workload": card["workload_percent"],
    }.get(metric)


def color_for(card, rules):
    for rule in rules:
        current = _rule_value(card, rule.get("metric"))
        target = rule.get("value")
        op = rule.get("op")
        try:
            match = {
                "eq": current == target,
                "gt": current > target,
                "gte": current >= target,
                "lt": current < target,
                "lte": current <= target,
            }.get(op, False)
        except TypeError:
            match = False
        if match:
            return {"color": rule["color"], "label": rule["label"]}
    if card["presence"] != "present":
        return {"color": "gray", "label": "غایب"}
    if card["in_progress_count"]:
        return {"color": "green", "label": "در حال انجام"}
    return {"color": "red", "label": "بدون کار در حال انجام"}


def validate_rules(rules):
    if not isinstance(rules, list) or len(rules) > 30:
        raise ValidationError("حداکثر ۳۰ قاعده رنگ‌بندی مجاز است.")
    for rule in rules:
        if (
            not isinstance(rule, dict)
            or rule.get("metric") not in {"presence", "in_progress", "overdue", "inactive_hours", "workload"}
            or rule.get("op") not in {"eq", "gt", "gte", "lt", "lte"}
            or rule.get("color") not in {"green", "red", "gray", "yellow", "orange", "blue"}
            or not isinstance(rule.get("label"), str)
            or len(rule["label"]) > 80
        ):
            raise ValidationError("شرط، رنگ یا برچسب قاعده معتبر نیست.")
        if rule["metric"] != "presence" and not isinstance(rule.get("value"), (int, float)):
            raise ValidationError("مقدار شرط باید عدد باشد.")
        if rule["metric"] == "presence" and rule.get("value") not in {"present", "absent"}:
            raise ValidationError("وضعیت حضور معتبر نیست.")
    return rules


def settings_for(workspace, manager):
    return DashboardTeamSettings.objects.get_or_create(workspace=workspace, user=manager)[0]


def company_administrators(workspace):
    from plane.db.models import RolePermission, UserPermissionException

    administrative_roles = RolePermission.objects.filter(
        role__workspace=workspace,
        permission__code="Role.Permission.Assign",
    ).values("role_id")
    assigned = (
        UserOrganizationRole.objects.filter(workspace=workspace, is_active=True, role__is_active=True)
        .filter(Q(role__system_key="admin") | Q(role_id__in=administrative_roles))
        .values("user_id")
    )
    direct = UserPermissionException.objects.filter(
        workspace=workspace,
        is_active=True,
        effect="ALLOW",
        permission__code="Role.Permission.Assign",
    ).values("user_id")
    built_in = UserOrganizationRole.objects.filter(
        workspace=workspace,
        user_id=OuterRef("member_id"),
        is_active=True,
        role__system_key="admin",
        role__is_active=True,
        role__deleted_at__isnull=True,
    )
    members = (
        WorkspaceMember.objects.filter(
            workspace=workspace,
            is_active=True,
            member__is_active=True,
            member__is_bot=False,
        )
        .filter(Q(member_id__in=assigned) | Q(member_id__in=direct))
        .select_related("member")
        .annotate(
            _company_system_admin=Exists(built_in),
        )
    )
    return [
        row.member
        for row in members
        if row._company_system_admin or has_permission(row.member, workspace, "Role.Permission.Assign")
    ]


def doing_q():
    from .ticket_core import clock_open_q

    return clock_open_q()


def active_tasks_for_members(workspace, viewer, user_ids, project_ids=None, limit=3):
    """One bounded query per assignment representation, never one query per card."""
    from .task_visibility import visible_issues

    rows = Issue.objects.filter(
        workspace=workspace,
        is_draft=False,
        archived_at__isnull=True,
        project__archived_at__isnull=True,
        project__deleted_at__isnull=True,
    ).filter(doing_q())
    if viewer is not None:
        rows = visible_issues(rows, viewer, workspace.slug)
    if project_ids is not None:
        rows = rows.filter(project_id__in=project_ids)
    assignments = IssueAssignee.objects.filter(
        workspace=workspace, issue_id__in=rows.values("pk"), assignee_id__in=user_ids
    )
    if limit:
        assignments = assignments.annotate(
            rank=Window(
                RowNumber(),
                partition_by=[F("assignee_id")],
                order_by=[F("issue__created_at").desc(), F("issue_id").asc()],
            )
        ).filter(rank__lte=limit)
    fields = ["id", "name", "sequence_id", "project_id", "target_anchor_at", "created_at"]
    result = defaultdict(list)
    for row in assignments.values("assignee_id", *["issue__" + field for field in fields]).order_by(
        "assignee_id", "-issue__created_at", "issue_id"
    ):
        result[row["assignee_id"]].append({field: row["issue__" + field] for field in fields})
    direct = rows.filter(assignee_id__in=user_ids).filter(
        ~Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk")))
    )
    if limit:
        direct = direct.annotate(
            rank=Window(RowNumber(), partition_by=[F("assignee_id")], order_by=[F("created_at").desc(), F("id").asc()])
        ).filter(rank__lte=limit)
    for row in direct.values("assignee_id", *fields).order_by("assignee_id", "-created_at", "id"):
        result[row["assignee_id"]].append(row)
    numbers = dict(
        EntityRecord.objects.filter(
            workspace=workspace,
            entity__adapter="ticket",
            source_id__in={row["id"] for tasks in result.values() for row in tasks},
        ).values_list("source_id", "number")
    )
    return {
        user_id: [
            {
                "id": str(row["id"]),
                "title": row["name"],
                "number": numbers.get(row["id"]) or f"#{row['sequence_id']}",
                "started_at": row["target_anchor_at"].isoformat() if row["target_anchor_at"] else None,
            }
            for row in sorted(
                {row["id"]: row for row in tasks}.values(),
                key=lambda row: (-row["created_at"].timestamp(), str(row["id"])),
            )[:limit]
        ]
        for user_id, tasks in result.items()
    }


def company_workload(workspace, *, now=None, project_ids=None, user_ids=None, viewer=None):
    """Count current assignments in bulk, using the same deadlines as work lists."""
    from .ticket_core import open_q, overdue_q

    now = now or timezone.now()
    queryset = Issue.objects.filter(
        workspace=workspace,
        is_draft=False,
        archived_at__isnull=True,
        project__archived_at__isnull=True,
        project__deleted_at__isnull=True,
    ).filter(open_q())
    if viewer is not None:
        from .project_visibility import project_scoped_rows

        queryset = project_scoped_rows(queryset, viewer, workspace)
    if project_ids is not None:
        queryset = queryset.filter(project_id__in=project_ids)
    doing = doing_q()
    # Transfer one aggregate per recipient, not every open ticket and assignment.
    assignments = IssueAssignee.objects.filter(workspace=workspace, issue_id__in=queryset.values("id"))
    if user_ids is not None:
        assignments = assignments.filter(assignee_id__in=user_ids)
    grouped = (
        assignments.order_by()
        .values("assignee_id")
        .annotate(
            open_count=Count("issue_id", distinct=True),
            in_progress_count=Count(
                "issue_id", filter=Q(issue_id__in=queryset.filter(doing).values("id")), distinct=True
            ),
            overdue_count=Count(
                "issue_id", filter=Q(issue_id__in=queryset.filter(overdue_q(now)).values("id")), distinct=True
            ),
        )
    )
    result = defaultdict(lambda: {"open_count": 0, "in_progress_count": 0, "overdue_count": 0})
    for row in grouped:
        result[row["assignee_id"]] = {key: row[key] for key in ("open_count", "in_progress_count", "overdue_count")}
    # Active relation rows remain authoritative; direct assignment is a fallback.
    active = IssueAssignee.objects.filter(issue_id=OuterRef("pk"))
    if user_ids is not None:
        queryset = queryset.filter(assignee_id__in=user_ids)
    direct = (
        queryset.exclude(assignee_id=None)
        .filter(~Exists(active))
        .order_by()
        .values("assignee_id")
        .annotate(
            open_count=Count("id"),
            in_progress_count=Count("id", filter=doing),
            overdue_count=Count("id", filter=overdue_q(now)),
        )
    )
    for row in direct:
        card = result[row["assignee_id"]]
        for key in ("open_count", "in_progress_count", "overdue_count"):
            card[key] += row[key]
    return result


def organization_memberships(workspace):
    units = {str(row.id): row for row in OrganizationUnit.objects.filter(workspace=workspace, is_active=True)}
    memberships = defaultdict(set)
    for user_id, unit_id in OrganizationUnitMember.objects.filter(
        unit__workspace=workspace,
        unit__is_active=True,
        is_active=True,
    ).values_list("user_id", "unit_id"):
        memberships[user_id].add(str(unit_id))
    for key, unit in units.items():
        if unit.manager_id:
            memberships[unit.manager_id].add(key)
    paths = {}
    for key in units:
        chain, current = [], key
        while current in units and current not in chain:
            chain.append(current)
            current = str(units[current].parent_id)
        paths[key] = list(reversed(chain))
    return units, memberships, paths


def organization_people(workspace, memberships, *, project_ids=None, user_ids=None, role_roster_ids=()):
    """Intersect chart membership with the existing company/project read scope."""
    people = WorkspaceMember.objects.filter(
        workspace=workspace,
        is_active=True,
        member__is_active=True,
        member__is_bot=False,
        member_id__in={uid for uid, units in memberships.items() if units} | set(role_roster_ids),
    )
    if user_ids is not None:
        people = people.filter(member_id__in=user_ids)
    if project_ids is not None:
        from plane.db.models import ProjectMember

        people = people.filter(
            member_id__in=ProjectMember.objects.filter(
                workspace=workspace,
                project_id__in=project_ids,
                is_active=True,
            ).values("member_id")
        )
    return people


def idle_company_cards(
    workspace,
    *,
    now=None,
    admin_ids=None,
    project_ids=None,
    user_ids=None,
    organization=None,
    role_roster_ids=(),
    include_busy=False,
    viewer=None,
):
    """Availability for active chart members within the existing read scope."""

    now = now or timezone.now()
    units, memberships, paths = organization if organization is not None else organization_memberships(workspace)
    if not any(memberships.values()) and not role_roster_ids:
        return []
    admins = admin_ids if admin_ids is not None else {user.id for user in company_administrators(workspace)}
    member_rows = organization_people(
        workspace, memberships, project_ids=project_ids, user_ids=user_ids, role_roster_ids=role_roster_ids
    ).exclude(member_id__in=set(admins) - set(role_roster_ids))
    workloads = company_workload(
        workspace, now=now, project_ids=project_ids, user_ids=member_rows.values("member_id"), viewer=viewer
    )
    busy = {uid for uid, counts in workloads.items() if counts["in_progress_count"]}
    if not include_busy:
        member_rows = member_rows.exclude(member_id__in=busy - set(role_roster_ids))
    members = list(
        member_rows.select_related("member", "member__avatar_asset").order_by("member__display_name", "member_id")
    )
    ids = [row.member_id for row in members]
    absences = presence_provider().status(workspace, ids, now)
    roles = defaultdict(list)
    for row in UserOrganizationRole.objects.filter(
        workspace=workspace,
        user_id__in=ids,
        is_active=True,
        role__is_active=True,
        role__deleted_at__isnull=True,
        role__workspace=workspace,
    ).select_related("role"):
        roles[row.user_id].append({"id": str(row.role_id), "name": row.role.name})
    events = EntityEvent.objects.filter(workspace=workspace, created_by_id__in=ids)
    if viewer is not None:
        from .project_visibility import project_scoped_rows

        hidden = Issue.objects.filter(workspace=workspace).exclude(
            pk__in=project_scoped_rows(Issue.objects.filter(workspace=workspace), viewer, workspace).values("pk")
        )
        events = events.exclude(record_id__in=hidden.values("pk"))
    if project_ids is not None:
        events = events.filter(
            record_id__in=Issue.objects.filter(workspace=workspace, project_id__in=project_ids).values("id")
        )
    activity = dict(
        events.values("created_by_id").annotate(latest=Max("created_at")).values_list("created_by_id", "latest")
    )
    capacities = dict(
        DashboardTeamSettings.objects.filter(workspace=workspace, user_id__in=ids).values_list("user_id", "capacity")
    )
    cards = []
    for row in members:
        uid, user = row.member_id, row.member
        unit_ids = sorted(memberships[uid], key=lambda key: (-len(paths[key]), str(units[key].title), key))
        unit = units[unit_ids[0]] if unit_ids else None
        absence = absences.get(uid)
        last = activity.get(uid)
        cards.append(
            {
                "id": str(uid),
                "name": user.display_name,
                "avatar": user.avatar_url or "",
                "position": roles[uid][0]["name"] if roles[uid] else "",
                "roles": roles[uid],
                "unit_id": str(unit.id) if unit else "",
                "unit": unit.title if unit else "بدون واحد",
                "unit_ids": unit_ids,
                "team": unit.title if unit else "بدون واحد",
                "unit_depth": len(paths[str(unit.id)]) - 1 if unit else 0,
                "unit_path": " / ".join(units[key].title for key in paths[str(unit.id)]) if unit else "",
                "substitute": None,
                "presence": "absent" if absence else "present",
                "presence_label": "غایب" if absence else "حاضر",
                "reason": absence["reason"] if absence else "",
                "return_at": absence["return_at"] if absence else None,
                "active_tasks": [],
                **workloads[uid],
                "capacity": capacities.get(uid, 8),
                "last_activity": last.isoformat() if last else None,
                "inactive_hours": round((now - last).total_seconds() / 3600, 1) if last else 999,
                "workload_percent": 0,
                "color": "gray" if absence else "red",
                "label": "بدون انجام کار",
            }
        )
    return cards


def team_scope(workspace, manager, request=None):
    """Use project responsibility or the existing organizational management scope."""
    from .project_responsibility import responsible_projects
    from .task_policy import is_workspace_administrator
    from .leave_requests import managed_user_ids
    from plane.db.models import Project, ProjectMember

    projects = Project.objects.filter(workspace=workspace, archived_at__isnull=True)
    from .project_visibility import visible_projects

    projects = visible_projects(projects, manager, workspace)
    visible_ids = list(projects.values_list("id", flat=True))
    if is_workspace_administrator(manager, workspace):
        return projects, None, None
    responsible = responsible_projects(manager, workspace).filter(id__in=visible_ids)
    ids = list(responsible.values_list("id", flat=True))
    if ids:
        return projects.filter(id__in=ids), ids, None
    people = managed_user_ids(manager, workspace, request)
    if not people:
        return projects.none(), [], []
    memberships = ProjectMember.objects.filter(workspace=workspace, member_id__in=people, is_active=True)
    projects = projects.filter(id__in=memberships.values("project_id"))
    return projects, None, people


def team_cards(workspace, manager, request=None, options=None, *, detail_user_id=None):
    if not has_permission(manager, workspace, "Dashboard.Team.View", request=request):
        raise PermissionDenied()
    options = options or {}
    projects, project_ids, user_ids = team_scope(workspace, manager, request)
    project_choices = list(projects.order_by("name").values("id", "name"))
    selected = options.get("project")
    if selected and str(selected) not in {str(row["id"]) for row in project_choices}:
        raise PermissionDenied("به کارت‌های این پروژه دسترسی ندارید.")
    project_ids = [selected] if selected else project_ids
    units, memberships, paths = organization_memberships(workspace)
    unrestricted_units = user_ids is None and project_ids is None
    organization_roles = [
        {"role_id": row.id, "role__name": row.name}
        for row in OrganizationRole.objects.filter(workspace=workspace, is_active=True)
    ]
    programming_role_ids = {rid for tab in programming_role_tabs(organization_roles) for rid in tab["role_ids"]}
    role_roster_ids = set(
        UserOrganizationRole.objects.filter(
            workspace=workspace, is_active=True, role_id__in=programming_role_ids
        ).values_list("user_id", flat=True)
    )
    user_ids = role_roster_ids if user_ids is None else role_roster_ids.intersection(user_ids)
    cards = idle_company_cards(
        workspace,
        project_ids=project_ids,
        viewer=manager,
        user_ids=user_ids,
        organization=(units, memberships, paths),
        role_roster_ids=role_roster_ids,
        include_busy=True,
    )
    people = organization_people(
        workspace, memberships, project_ids=project_ids, user_ids=user_ids, role_roster_ids=role_roster_ids
    )
    people_ids = set(people.values_list("member_id", flat=True))
    visible_units = (
        set(units)
        if unrestricted_units
        else {ancestor for uid in people_ids for key in memberships[uid] for ancestor in paths[key]}
    )
    role_choices = (
        UserOrganizationRole.objects.filter(
            workspace=workspace,
            user_id__in=people_ids,
            is_active=True,
            role__is_active=True,
            role__deleted_at__isnull=True,
            role__workspace=workspace,
        )
        .values("role_id", "role__name")
        .distinct()
        .order_by("role__name", "role_id")
    )
    filters = {
        "tabs": programming_role_tabs(role_choices),
        "projects": [{"id": str(row["id"]), "name": row["name"]} for row in project_choices],
        "units": [
            {
                "id": key,
                "name": " / ".join(units[parent].title for parent in paths[key]),
                "parent_id": str(units[key].parent_id) if str(units[key].parent_id) in visible_units else None,
            }
            for key in sorted(
                visible_units, key=lambda key: tuple((units[parent].title, parent) for parent in paths[key])
            )
        ],
        "roles": [{"id": str(row["role_id"]), "name": row["role__name"]} for row in role_choices],
    }
    manager_settings = settings_for(workspace, manager)
    from .leave_requests import managed_user_ids

    private_ids = {str(uid) for uid in managed_user_ids(manager, workspace, request)} | {str(manager.id)}
    for card in cards:
        if card["id"] not in private_ids:
            card.update(reason="", return_at=None)
        card.update(color_for(card, manager_settings.rules))
    term = str(options.get("search", "")).strip().casefold()[:100]
    group = options.get("group", "")
    if group:
        tab = next((tab for tab in filters["tabs"] if tab["id"] == group), None)
        if tab is None:
            raise ValidationError("گروه کارت‌های تیم معتبر نیست.")
        cards = [card for card in cards if any(role["id"] in tab["role_ids"] for role in card["roles"])]
    if term:
        cards = [card for card in cards if term in card["name"].casefold()]
    for key in ("unit", "role", "status"):
        value = options.get(key)
        if value:
            cards = [
                card
                for card in cards
                if (
                    any(
                        value in paths[unit_id]
                        if options.get("descendants") in (True, "true", "1")
                        else value == unit_id
                        for unit_id in card["unit_ids"]
                    )
                    if key == "unit"
                    else any(role["id"] == value for role in card["roles"])
                    if key == "role"
                    else card["color"] == value
                )
            ]
    if options.get("availability") == "idle":
        cards = [card for card in cards if card["in_progress_count"] == 0]
    elif options.get("availability") not in (None, "", "all"):
        raise ValidationError("فیلتر وضعیت کاری معتبر نیست.")
    task_ids = [card["id"] for card in cards if not detail_user_id or card["id"] == str(detail_user_id)]
    tasks = (
        active_tasks_for_members(workspace, manager, task_ids, project_ids, limit=None if detail_user_id else 3)
        if task_ids
        else {}
    )
    for card in cards:
        card["active_tasks"] = tasks.get(UUID(card["id"]), [])
    summary = defaultdict(int)
    for card in cards:
        summary[card["color"]] += 1
    return {
        "cards": cards,
        "summary": dict(summary),
        "filters": filters,
        "settings": {"refresh_seconds": 45},
        "empty": "فردی با فیلترهای انتخاب‌شده پیدا نشد." if not cards else None,
    }


def send_daily_idle_summary(workspace, *, now=None):
    from django.db import transaction
    from zoneinfo import ZoneInfo
    from plane.db.models import Workspace

    now = now or timezone.now()
    local = now.astimezone(ZoneInfo("Asia/Tehran"))
    if local.hour != 8:
        return 0
    with transaction.atomic():
        Workspace.objects.select_for_update().get(pk=workspace.pk)
        admins = company_administrators(workspace)
        cards = idle_company_cards(workspace, now=now, admin_ids={user.id for user in admins})
        count = 0
        for admin in admins:
            if Notification.objects.filter(
                workspace=workspace,
                receiver=admin,
                sender="crm:daily-idle-summary",
                data__date=local.date().isoformat(),
            ).exists():
                continue
            names = "، ".join(card["name"] for card in cards)
            from .crm_notifications import notify_members

            sent = notify_members(
                workspace.id,
                [admin.id],
                actor_id=None,
                sender="crm:daily-idle-summary",
                entity_name="team_idle_summary",
                entity_id=str(workspace.id),
                title="گزارش افراد بدون کار ساعت ۸",
                message=f"افراد بدون کار: {names}" if names else "همهٔ کارکنان کار دارند.",
                data={
                    "date": local.date().isoformat(),
                    "users": [{"id": card["id"], "name": card["name"]} for card in cards],
                },
            )
            count += len(sent)
        return count


def save_team_settings(workspace, manager, data, request=None):
    required = "Dashboard.Team.Rules" if "rules" in data else "Dashboard.Team.View"
    if not has_permission(manager, workspace, required, request=request):
        raise PermissionDenied()
    row = settings_for(workspace, manager)
    before = {"rules": row.rules, "alert_enabled": row.alert_enabled, "alert_minutes": row.alert_minutes}
    if "rules" in data:
        row.rules = validate_rules(data["rules"])
    if "alert_enabled" in data:
        if not isinstance(data["alert_enabled"], bool):
            raise ValidationError("وضعیت هشدار معتبر نیست.")
        row.alert_enabled = data["alert_enabled"]
    if "alert_minutes" in data:
        minutes = data["alert_minutes"]
        if not isinstance(minutes, int) or not 5 <= minutes <= 480:
            raise ValidationError("فاصله هشدار باید بین ۵ و ۴۸۰ دقیقه باشد.")
        row.alert_minutes = minutes
    for key in ("workday_start", "workday_end"):
        if key in data:
            try:
                value = time.fromisoformat(data[key])
            except (TypeError, ValueError):
                raise ValidationError("ساعت کاری معتبر نیست.")
            setattr(row, key, value)
    start = time.fromisoformat(row.workday_start) if isinstance(row.workday_start, str) else row.workday_start
    end = time.fromisoformat(row.workday_end) if isinstance(row.workday_end, str) else row.workday_end
    if start >= end:
        raise ValidationError("پایان ساعت کاری باید پس از شروع باشد.")
    if "capacity" in data:
        capacity = data["capacity"]
        if not isinstance(capacity, int) or not 1 <= capacity <= 1000:
            raise ValidationError("ظرفیت باید بین ۱ تا ۱۰۰۰ باشد.")
        row.capacity = capacity
    row.save()
    emit_definition(
        workspace,
        manager,
        "dashboard.team_rules_changed",
        row,
        before,
        {"rules": row.rules, "alert_enabled": row.alert_enabled, "alert_minutes": row.alert_minutes},
    )
    return row
