# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Authentication shares the application's validated redirect origin helper."""

from plane.utils.host import base_host, user_ip

__all__ = ["base_host", "user_ip"]
