# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Module imports
from .base import BaseSerializer
from rest_framework import serializers

from plane.db.models import State, StateGroup


class StateSerializer(BaseSerializer):
    order = serializers.FloatField(required=False)

    class Meta:
        model = State
        fields = [
            "id",
            "project_id",
            "workspace_id",
            "name",
            "color",
            "group",
            "semantic_code",
            "default",
            "description",
            "sequence",
            "order",
        ]
        read_only_fields = ["workspace", "project"]

    def validate(self, attrs):
        if attrs.get("group") == StateGroup.TRIAGE.value:
            raise serializers.ValidationError("نمی‌توان وضعیت بررسی اولیه را ایجاد کرد")
        from plane.utils.work_statuses import STATUS_GROUPS

        if (
            self.instance
            and "group" in attrs
            and attrs["group"] != self.instance.group
            and "semantic_code" not in attrs
        ):
            attrs["semantic_code"] = None
        meaning = attrs.get("semantic_code", getattr(self.instance, "semantic_code", None))
        group = attrs.get("group", getattr(self.instance, "group", "backlog"))
        if meaning and STATUS_GROUPS.get(meaning) != group:
            raise serializers.ValidationError({"semantic_code": "معنای وضعیت با گروه آن سازگار نیست."})
        return attrs


class StateLiteSerializer(BaseSerializer):
    class Meta:
        model = State
        fields = ["id", "name", "color", "group", "semantic_code"]
        read_only_fields = fields
