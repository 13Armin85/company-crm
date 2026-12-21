# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from plane.db.models import WorkspaceMember, ProjectMember
from functools import wraps
from rest_framework.response import Response
from rest_framework import status

from enum import Enum


class ROLE(Enum):
    ADMIN = 20
    MEMBER = 15
    GUEST = 5


def allow_permission(allowed_roles, level="PROJECT", creator=False, model=None):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(instance, request, *args, **kwargs):
            if level == "PROJECT" and kwargs.get("project_id"):
                from plane.app.services.project_visibility import visible_projects
                from plane.app.services.access_control import has_permission
                from plane.db.models import Project

                manages_members = getattr(instance, "project_membership_management", False) and has_permission(
                    request.user, kwargs["slug"], "Project.Member.Manage", request=request
                )
                if not manages_members and not visible_projects(
                    Project.objects.filter(pk=kwargs["project_id"]), request.user, kwargs["slug"]
                ).exists():
                    return Response({"error": "شما عضو فعال این پروژه نیستید"}, status=status.HTTP_403_FORBIDDEN)
            # Check for creator if required
            if creator and model:
                # check if the user is part of the workspace or not
                if not WorkspaceMember.objects.filter(
                    member=request.user,
                    workspace__slug=kwargs["slug"],
                    is_active=True,
                ).exists():
                    return Response(
                        {"error": "شما به این مجوزها دسترسی ندارید"},
                        status=status.HTTP_403_FORBIDDEN,
                    )

                obj = model.objects.filter(id=kwargs["pk"], created_by=request.user).exists()
                if obj:
                    return view_func(instance, request, *args, **kwargs)

            # Convert allowed_roles to their values if they are enum members
            allowed_role_values = [role.value if isinstance(role, ROLE) else role for role in allowed_roles]

            # Check role permissions
            if level == "WORKSPACE":
                if WorkspaceMember.objects.filter(
                    member=request.user,
                    workspace__slug=kwargs["slug"],
                    role__in=allowed_role_values,
                    is_active=True,
                ).exists():
                    return view_func(instance, request, *args, **kwargs)
            else:
                from plane.db.models import UserOrganizationRole

                if WorkspaceMember.objects.filter(
                    member=request.user, workspace__slug=kwargs["slug"], is_active=True
                ).exists() and UserOrganizationRole.objects.filter(
                    user=request.user, workspace__slug=kwargs["slug"], is_active=True,
                    role__system_key="admin", role__is_active=True, role__deleted_at__isnull=True,
                ).exists():
                    return view_func(instance, request, *args, **kwargs)
                is_user_has_allowed_role = ProjectMember.objects.filter(
                    member=request.user,
                    workspace__slug=kwargs["slug"],
                    project_id=kwargs["project_id"],
                    role__in=allowed_role_values,
                    is_active=True,
                ).exists()

                # Return if the user has the allowed role else if they are workspace admin and part of the project regardless of the role # noqa: E501
                if is_user_has_allowed_role:
                    return view_func(instance, request, *args, **kwargs)

            # Return permission denied if no conditions are met
            return Response(
                {"error": "شما به این مجوزها دسترسی ندارید"},
                status=status.HTTP_403_FORBIDDEN,
            )

        return _wrapped_view

    return decorator
