# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.contrib.auth import login
from django.conf import settings
import time

# Module imports
from plane.utils.host import base_host
from plane.utils.ip_address import get_client_ip


def user_login(request, user, is_app=False, is_admin=False, is_space=False):
    login(request=request, user=user)

    # If is admin cookie set the custom age
    if is_admin:
        request.session.set_expiry(settings.ADMIN_SESSION_COOKIE_AGE)
    else:
        request.session.set_expiry(0)
    request.session["_crm_expires_at"] = time.time() + (
        settings.ADMIN_SESSION_COOKIE_AGE if is_admin else settings.SESSION_COOKIE_AGE
    )

    device_info = {
        "user_agent": request.META.get("HTTP_USER_AGENT", ""),
        "ip_address": get_client_ip(request=request),
        "domain": base_host(request=request, is_app=is_app, is_admin=is_admin, is_space=is_space),
    }
    request.session["device_info"] = device_info
    request.session.save()
    if is_app:
        from plane.app.services.crm_notifications import notify_login
        from plane.utils.exception_logger import log_exception

        try:
            notify_login(user, request)
        except Exception as exc:
            # An optional event must not prevent an otherwise successful sign-in.
            log_exception(exc)
    return
