"""Single source of truth for CRM authorization and temporary substitution."""

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from plane.db.models import (
    OrganizationPermission,
    OrganizationUnit,
    OrganizationUnitMember,
    ProjectMember,
    RolePermission,
    UserAbsence,
    UserOrganizationRole,
    UserPermissionException,
    Workspace,
    WorkspaceMember,
)
from .permission_registry import ADMIN_ONLY_PERMISSIONS, DESIGNER_PERMISSIONS, PERMISSION_REGISTRY, permission_registry


def active_period(queryset, now):
    return queryset.filter(Q(starts_at__isnull=True) | Q(starts_at__lte=now)).filter(
        Q(ends_at__isnull=True) | Q(ends_at__gt=now)
    )


def role_permissions(user_id, workspace_id):
    return (
        RolePermission.objects.filter(
            role__workspace_id=workspace_id,
            role__is_active=True,
            role__deleted_at__isnull=True,
            role__user_roles__user_id=user_id,
            role__user_roles__workspace_id=workspace_id,
            role__user_roles__is_active=True,
            role__user_roles__deleted_at__isnull=True,
            permission__workspace_id=workspace_id,
            permission__is_active=True,
            permission__deleted_at__isnull=True,
        )
        .values("permission__code", "permission__is_delegatable", "role_id", "role__name", "role__system_key")
        .distinct()
    )


def delegation_context(workspace, now=None):
    """Resolve all substitutions in batches; no transitive or exception inheritance."""
    from .entity_schema import schema_request_cache

    read_cache = schema_request_cache.get()
    if now is None and read_cache is not None:
        now = read_cache.setdefault("authorization_now", timezone.now())
    now = now or timezone.now()
    workspace_id = getattr(workspace, "id", workspace)
    key = ("delegation-context", str(workspace_id), now)
    if read_cache is not None and key in read_cache:
        return read_cache[key]
    absences = {
        row.user_id: row
        for row in UserAbsence.objects.filter(
            workspace_id=workspace_id, status="scheduled", starts_at__lte=now, ends_at__gt=now
        )
    }
    members = set(
        WorkspaceMember.objects.filter(workspace_id=workspace_id, is_active=True, member__is_active=True).values_list(
            "member_id", flat=True
        )
    )
    result = {}
    units = (
        OrganizationUnit.objects.filter(workspace_id=workspace_id, is_active=True, manager_id__in=absences)
        .select_related("manager")
        .prefetch_related("delegates__user")
    )
    for unit in units:
        if unit.manager_id not in members:
            continue
        for delegate in unit.delegates.all():
            if (
                delegate.deleted_at is None
                and delegate.is_active
                and delegate.user_id in members
                and delegate.user_id not in absences
                and delegate.user_id != unit.manager_id
            ):
                absence = absences[unit.manager_id]
                result[unit.id] = {
                    "unit_id": str(unit.id),
                    "unit_name": unit.title,
                    "manager_id": unit.manager_id,
                    "manager_name": unit.manager.display_name or unit.manager.username,
                    "user_id": delegate.user_id,
                    "user_name": delegate.user.display_name or delegate.user.username,
                    "reason": absence.reason,
                    "starts_at": absence.starts_at,
                    "ends_at": absence.ends_at,
                }
                break
    if read_cache is not None:
        read_cache[key] = result
    return result


def permission_exceptions(user, workspace, now):
    return active_period(
        UserPermissionException.objects.filter(
            workspace=workspace, user=user, is_active=True,
            permission__workspace=workspace, permission__is_active=True, permission__deleted_at__isnull=True,
        ),
        now,
    )


def denied_permissions(user, workspace, now):
    return set(permission_exceptions(user, workspace, now).filter(effect="DENY").values_list("permission__code", flat=True))


def get_effective_permissions(user, workspace, *, now=None, include_delegation=True, admin_override=True):
    from .entity_schema import schema_request_cache

    read_cache = schema_request_cache.get()
    workspace_id = getattr(workspace, "id", workspace)
    key = ("permission-catalog", str(workspace_id))
    shared = read_cache.get(key) if read_cache is not None else None
    if shared is None:
        workspace_row = workspace if hasattr(workspace, "id") else Workspace.objects.get(pk=workspace_id)
        registry = permission_registry(workspace_row)
        catalog = list(
            OrganizationPermission.objects.filter(workspace_id=workspace_id, is_active=True, code__in=registry).values(
                "id", "code", "name", "category", "description"
            )
        )
        shared = (workspace_row, registry, catalog)
        if read_cache is not None:
            read_cache[key] = shared
    workspace_row, registry, catalog = shared
    if now is None and read_cache is not None:
        now = read_cache.setdefault("authorization_now", timezone.now())
    now = now or timezone.now()
    if (
        not user.is_authenticated
        or not user.is_active
        or not WorkspaceMember.objects.filter(workspace_id=workspace_id, member=user, is_active=True).exists()
    ):
        return {"permissions": [], "explanations": [], "role_grants": [], "is_admin": False}
    from .unit_reports import UNIT_REPORTS_PERMISSION, active_roles, has_manager_role

    roles = list(active_roles(user, workspace_row))
    system_roles = {key for key, _ in roles}

    # Built-in administrators retain full access in their own workspace.
    if admin_override and "admin" in system_roles:
        from .permission_registry import EXPLICIT_ROUTING_PERMISSIONS
        from .extension_access import reviewers

        routed = (
            set(EXPLICIT_ROUTING_PERMISSIONS) if reviewers(workspace_row, now).filter(pk=user.pk).exists() else set()
        )
        granted = (set(registry) - EXPLICIT_ROUTING_PERMISSIONS) | routed
        if not user.is_bot:
            granted.add(UNIT_REPORTS_PERMISSION)
        denied = denied_permissions(user, workspace_row, now)
        granted.difference_update(denied)
        explanations = [
            {
                **permission,
                "source": "user_deny" if permission["code"] in denied else "role" if permission["code"] in granted else "no_access",
                "granted": permission["code"] in granted,
            }
            for permission in catalog
        ]
        return {
            "permissions": sorted(granted),
            "explanations": explanations,
            "role_grants": explanations,
            "is_admin": True,
        }
    sources = {}
    for row in role_permissions(user.id, workspace_id):
        # Historical default member grants must not authorize ticket creation.
        # Explicit custom roles and direct ALLOW exceptions still do.
        if row["permission__code"] == "Issue.Create" and row["role__system_key"] == "member":
            continue
        entry = sources.setdefault(row["permission__code"], {"source": "role", "role_ids": []})
        entry["role_ids"].append(str(row["role_id"]))
        entry.setdefault("role_names", []).append(row["role__name"])
    # Snapshot permanent provenance before delegation and direct exceptions
    # replace the effective source. DENY must not erase the role grant.
    role_grants = [
        {**permission, **sources[permission["code"]]} for permission in catalog if permission["code"] in sources
    ]
    if include_delegation:
        contexts = [item for item in delegation_context(workspace_id, now).values() if item["user_id"] == user.id]
        manager_ids = {item["manager_id"] for item in contexts}
        grants = (
            RolePermission.objects.filter(
                role__workspace_id=workspace_id,
                role__is_active=True,
                role__deleted_at__isnull=True,
                role__user_roles__user_id__in=manager_ids,
                role__user_roles__workspace_id=workspace_id,
                role__user_roles__is_active=True,
                role__user_roles__deleted_at__isnull=True,
                permission__workspace_id=workspace_id,
                permission__is_active=True,
                permission__deleted_at__isnull=True,
                permission__is_delegatable=True,
                permission__code__in=[
                    code for code, definition in PERMISSION_REGISTRY.items() if definition["is_delegatable"]
                ],
            )
            .values("permission__code", "role__user_roles__user_id", "role__system_key")
            .distinct()
        )
        for row in grants:
            code = row["permission__code"]
            if code == "Issue.Create" and row["role__system_key"] == "member":
                continue
            if code in sources and sources[code]["source"] == "role":
                continue
            entry = sources.setdefault(code, {"source": "delegation", "delegations": []})
            entry["delegations"].extend(
                {**item, "manager_id": str(item["manager_id"]), "user_id": str(item["user_id"])}
                for item in contexts
                if item["manager_id"] == row["role__user_roles__user_id"]
            )
    exceptions = list(
        permission_exceptions(user, workspace_row, now)
        .order_by("created_at", "id")
        .values("id", "effect", "permission__code")
    )
    effects = {}
    for row in exceptions:
        effects.setdefault(row["permission__code"], set()).add(row["effect"])
    # DENY is applied last and therefore always wins, even across overlapping exceptions.
    for effect, source in (("ALLOW", "user_allow"), ("DENY", "user_deny")):
        for row in exceptions:
            if row["effect"] == effect:
                sources[row["permission__code"]] = {"source": source, "exception_id": str(row["id"])}
    # Every active member has a personal assistant, without granting the reports module.
    if not user.is_bot and sources.get("Assistant.View", {}).get("source") != "user_deny":
        sources["Assistant.View"] = {"source": "personal_assistant"}
    if "admin" not in system_roles:
        for code in ADMIN_ONLY_PERMISSIONS:
            sources[code] = {"source": "admin_only"}
        designer_access = sources.get("FormDesigner.Access", {}).get("source") not in {None, "user_deny", "admin_only"}
        for code in DESIGNER_PERMISSIONS:
            if sources.get(code, {}).get("source") == "user_deny":
                continue
            if designer_access:
                sources[code] = {"source": "designer_access"}
            else:
                sources[code] = {"source": "designer_required"}
    for read_code in ("Issue.ViewAll", "Issue.ViewUnprojected"):
        read_all = sources.get(read_code)
        if read_all and read_all["source"] not in {"user_deny", "admin_only"} and "Issue.View" not in sources:
            sources["Issue.View"] = {**read_all, "implied_by": read_code}
    from .project_responsibility import responsible_projects

    managed_projects = list(responsible_projects(user, workspace_id).values_list("id", flat=True))
    for code in ("Issue.ViewManagedProjects", "Dashboard.Team.View"):
        if managed_projects and sources.get(code, {}).get("source") != "user_deny":
            sources[code] = {"source": "project_responsibility", "project_ids": list(map(str, managed_projects))}
        elif not managed_projects and code == "Issue.ViewManagedProjects":
            sources.pop(code, None)
    if managed_projects:
        for code in ("Issue.View", "Project.View", "Dashboard.Personal.Manage"):
            if code not in sources:
                sources[code] = {"source": "project_responsibility", "project_ids": list(map(str, managed_projects))}
    from .organizational_tasks import manager_scope

    organizational = manager_scope(user, workspace_row)
    if organizational:
        for code in (
            "Issue.View",
            "Issue.Create",
            "Issue.Edit",
            "Issue.Status.Edit",
            "Routing.Route",
            "Project.View",
            "Issue.ViewManagedProjects",
            "Access.EffectivePermission.View",
            "Access.UserException.View",
            "Access.UserException.Manage",
        ):
            if sources.get(code, {}).get("source") != "user_deny":
                sources[code] = {
                    "source": "organizational_management",
                    "project_ids": list(map(str, organizational["projects"])),
                }
    explanations = [
        {
            **permission,
            **sources.get(permission["code"], {"source": "no_access"}),
            "exception_effects": sorted(effects.get(permission["code"], set())),
            "has_conflict": len(effects.get(permission["code"], set())) > 1,
            "granted": permission["code"] in sources
            and sources[permission["code"]]["source"] not in {"user_deny", "admin_only", "designer_required"},
        }
        for permission in catalog
    ]
    granted = {row["code"] for row in explanations if row["granted"]}
    if not user.is_bot and (organizational or has_manager_role(roles)):
        granted.add(UNIT_REPORTS_PERMISSION)
    return {
        "permissions": sorted(granted),
        "explanations": explanations,
        "role_grants": role_grants,
        "is_admin": "admin" in system_roles,
    }


def resolve_workspace(workspace, request=None):
    """Reuse a workspace only within the current request, never across users or writes."""
    from .entity_schema import schema_request_cache

    read_cache = schema_request_cache.get()
    if isinstance(workspace, str):
        workspaces = (
            read_cache.setdefault("permission_workspaces", {})
            if read_cache is not None
            else getattr(request, "_crm_workspaces", {})
            if request is not None
            else {}
        )
        if workspace not in workspaces:
            workspaces[workspace] = Workspace.objects.filter(slug=workspace).first()
        if request is not None:
            request._crm_workspaces = workspaces
        workspace = workspaces[workspace]
    return workspace


def has_permission(user, workspace, permission_code, *, request=None):
    from .entity_schema import schema_request_cache
    from .unit_reports import UNIT_REPORTS_PERMISSION

    read_cache = schema_request_cache.get()
    workspace = resolve_workspace(workspace, request)
    if workspace is None:
        return False
    if permission_code != UNIT_REPORTS_PERMISSION and permission_code not in PERMISSION_REGISTRY:
        from plane.db.models import EntityType

        parts = permission_code.split(".")
        if len(parts) != 3 or parts[0] != "Page" or parts[2] not in {"View", "Edit", "Delete"}:
            return False
        pages = read_cache.setdefault("permission_pages", {}) if read_cache is not None else {}
        page_key = (str(getattr(workspace, "pk", workspace)), parts[1])
        if page_key not in pages:
            pages[page_key] = EntityType.objects.filter(
                workspace=workspace, code=parts[1], adapter="", parent__isnull=True, is_active=True
            ).exists()
        if not pages[page_key]:
            return False
    key = (str(user.id), str(getattr(workspace, "id", workspace)))
    if read_cache is not None:
        # Match get_effective_permissions' administrator override without
        # building the entire permission catalog (and extension-review routing)
        # for each ordinary read. Explicit review routing remains independent.
        from .permission_registry import EXPLICIT_ROUTING_PERMISSIONS
        from .task_policy import is_workspace_administrator

        if (
            permission_code not in EXPLICIT_ROUTING_PERMISSIONS
            and permission_code != UNIT_REPORTS_PERMISSION
            and is_workspace_administrator(user, workspace)
        ):
            denied = read_cache.setdefault("administrator_denials", {})
            if key not in denied:
                now = read_cache.setdefault("authorization_now", timezone.now())
                denied[key] = denied_permissions(user, workspace, now)
            return permission_code not in denied[key]
    if request is None and read_cache is None:
        return permission_code in get_effective_permissions(user, workspace)["permissions"]
    cache = (
        read_cache.setdefault("effective_permissions", {})
        if read_cache is not None
        else getattr(request, "_crm_permissions", {})
    )
    if key not in cache:
        cache[key] = set(get_effective_permissions(user, workspace)["permissions"])
    if request is not None:
        request._crm_permissions = cache
    return permission_code in cache[key]


def explain_permission(user, workspace, permission_code):
    return next(
        (row for row in get_effective_permissions(user, workspace)["explanations"] if row["code"] == permission_code),
        {"code": permission_code, "granted": False, "source": "no_access"},
    )


def _org_scope(workspace, request=None):
    """Active units and each user's units (membership or management), cached per request."""
    from .entity_schema import schema_request_cache

    read_cache = schema_request_cache.get()
    scopes = (
        read_cache.setdefault("organization_scope", {})
        if read_cache is not None
        else getattr(request, "_crm_absence_scope", {})
        if request is not None
        else {}
    )
    key = str(workspace.id)
    if key not in scopes:
        units = {unit.id: unit for unit in OrganizationUnit.objects.filter(workspace=workspace, is_active=True)}
        target_units = {}
        for user_id, unit_id in OrganizationUnitMember.objects.filter(
            unit__workspace=workspace, unit__is_active=True, unit__deleted_at__isnull=True, is_active=True
        ).values_list("user_id", "unit_id"):
            target_units.setdefault(user_id, set()).add(unit_id)
        for unit in units.values():
            if unit.manager_id:
                target_units.setdefault(unit.manager_id, set()).add(unit.id)
        scopes[key] = (units, target_units)
        if request is not None:
            request._crm_absence_scope = scopes
    return scopes[key]


def manager_chains(target, workspace, *, request=None):
    """For each unit of ``target`` (sorted by title), the managers above them, nearest first.

    Units without a manager and units the target manages are skipped, so the
    first entry of a chain is the target's direct manager and the next one the
    upper manager. Each entry is ``(manager_id, unit)``. This is the single
    implementation of "direct" / "ancestor" scope shared by absences, work
    schedules and workflow assignee resolution.
    """
    units, target_units = _org_scope(workspace, request)
    chains = []
    for unit_id in sorted(target_units.get(target.id, set()), key=lambda uid: (units[uid].title, str(uid))):
        unit, visited, chain = units.get(unit_id), set(), []
        while unit and unit.id not in visited:
            visited.add(unit.id)
            if unit.manager_id and unit.manager_id != target.id and (not chain or chain[-1][0] != unit.manager_id):
                chain.append((unit.manager_id, unit))
            unit = units.get(unit.parent_id)
        chains.append((units[unit_id], chain))
    return chains


def management_relation(actor, target, workspace, *, request=None):
    """Return "direct", "ancestor" or None for actor's managerial scope over target.

    Shared by absences and work schedules: the nearest manager above the target
    (skipping units the target manages and units without a manager) is
    "direct"; any manager further up is "ancestor". Unit delegates are not part
    of the scope.
    """
    if actor.id == target.id:
        return None
    relation = None
    for _, chain in manager_chains(target, workspace, request=request):
        for index, (manager_id, _) in enumerate(chain):
            if manager_id == actor.id:
                if index == 0:
                    return "direct"
                relation = "ancestor"
                break
    return relation


def permission_management_scope(actor, target, workspace, request=None):
    from .task_policy import is_workspace_administrator

    return is_workspace_administrator(actor, workspace) or (
        not is_workspace_administrator(target, workspace)
        and management_relation(actor, target, workspace, request=request) is not None
    )


def can_manage_permission(actor, workspace, code, request=None):
    from .permission_registry import ADMIN_ONLY_PERMISSIONS
    from .task_policy import is_workspace_administrator

    if is_workspace_administrator(actor, workspace):
        return True
    return (
        code not in ADMIN_ONLY_PERMISSIONS
        and code != "Access.UserException.Manage"
        and not code.startswith(("Role.", "User.Role."))
        and has_permission(actor, workspace, code, request=request)
    )


def can_manage_absence(actor, target, workspace, code, *, request=None):
    if not has_permission(actor, workspace, code, request=request):
        return False
    if has_permission(actor, workspace, "Absence.ManageAll", request=request):
        return True
    return management_relation(actor, target, workspace, request=request) is not None


ADMIN_REQUIRED = {"User.View", "User.Role.Assign", "Role.View", "Role.Permission.Assign", "Access.UserException.Manage"}


def ensure_admin_available(workspace, *, excluding_user_id=None):
    """Call inside a transaction holding the Workspace row lock, after mutation."""
    admins = list(
        WorkspaceMember.objects.filter(
            workspace=workspace,
            is_active=True,
            member__is_active=True,
            member__organization_roles__workspace=workspace,
            member__organization_roles__is_active=True,
            member__organization_roles__deleted_at__isnull=True,
            member__organization_roles__role__is_active=True,
            member__organization_roles__role__deleted_at__isnull=True,
            member__organization_roles__role__system_key="admin",
        )
        .exclude(member_id=excluding_user_id)
        .select_related("member")
        .distinct()
    )
    now = timezone.now()
    boundaries = {now}
    for starts_at, ends_at in UserPermissionException.objects.filter(
        workspace=workspace,
        user_id__in=[row.member_id for row in admins],
        is_active=True,
        permission__code__in=ADMIN_REQUIRED,
    ).values_list("starts_at", "ends_at"):
        boundaries.update(value for value in (starts_at, ends_at) if value and value > now)
    # A scheduled denial or an expiring allow must not silently lock out all admins.
    for boundary in sorted(boundaries):
        if not any(
            ADMIN_REQUIRED.issubset(
                get_effective_permissions(
                    row.member, workspace, now=boundary, include_delegation=False, admin_override=False
                )["permissions"]
            )
            for row in admins
        ):
            raise ValidationError({"access": "The last workspace administrator cannot lose administrative access."})


def sync_plane_membership(workspace, user):
    """Plane compatibility only; CRM decisions never read the numeric role."""
    admin = UserOrganizationRole.objects.filter(
        workspace=workspace,
        user=user,
        is_active=True,
        role__is_active=True,
        role__deleted_at__isnull=True,
        role__system_key="admin",
    ).exists()
    role = 20 if admin else 15
    WorkspaceMember.objects.filter(workspace=workspace, member=user).update(role=role)
    ProjectMember.objects.filter(workspace=workspace, member=user).update(role=role)
