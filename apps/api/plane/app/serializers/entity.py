"""Validated, workspace-scoped definition APIs. Runtime schemas use entity_schema."""

import re

from rest_framework import serializers

from plane.db.models import EntityType, LookupCategory, LookupValue, FieldDefinition
from plane.app.services.entity_schema import validate_field_config
from plane.app.services.permission_registry import PERMISSION_REGISTRY


class ScopedDefinitionSerializer(serializers.ModelSerializer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        workspace = self.context["workspace"]
        for key in ("parent", "category", "lookup", "relation_entity"):
            if key in self.fields and hasattr(self.fields[key], "queryset"):
                field = self.fields[key]
                scope = (
                    {"category__workspace": workspace}
                    if field.queryset.model is LookupValue
                    else {"workspace": workspace}
                )
                field.queryset = field.queryset.filter(**scope)

    def validate_code(self, value):
        from django.db.models import JSONField

        if self.Meta.model is FieldDefinition and ("__" in value or value in JSONField().get_lookups()):
            raise serializers.ValidationError("این کد فیلد رزرو شده است؛ کد دیگری بدون دو زیرخط پیاپی انتخاب کنید.")
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,79}", value):
            raise serializers.ValidationError(
                "کد باید با حرف کوچک انگلیسی شروع شود و فقط حرف، عدد، خط تیره یا زیرخط داشته باشد."
            )
        if self.instance and value != self.instance.code:
            if self.Meta.model is not FieldDefinition:
                raise serializers.ValidationError("کد پایدار پس از ایجاد قابل تغییر نیست.")
            from plane.app.services.field_lifecycle import assert_can_rename

            assert_can_rename(self.instance)
            if FieldDefinition.objects.filter(workspace=self.instance.workspace, code=value).exists():
                raise serializers.ValidationError("این کد برای فیلد دیگری استفاده شده است.")
        return value


class EntityTypeSerializer(ScopedDefinitionSerializer):
    navigation_category = serializers.CharField(required=False, allow_blank=True)
    navigation_order = serializers.IntegerField(required=False, min_value=0, max_value=9999)
    ticket_type_default = serializers.BooleanField(required=False)

    def create(self, validated_data):
        preferred = validated_data.pop("ticket_type_default", None)
        category = validated_data.pop("navigation_category", "")
        order = validated_data.pop("navigation_order", 0)
        if category or order:
            validated_data["view_settings"] = {
                "navigation_category": category,
                "navigation_order": order,
                **({"internal_correspondence": True} if category == "correspondence" else {}),
            }
        if preferred is not None:
            validated_data["view_settings"] = {
                **validated_data.get("view_settings", {}),
                "ticket_type_default": preferred,
            }
        row = super().create(validated_data)
        self._retain_one_default(row, preferred)
        from plane.app.services.entity_issue_types import native_type_for_subtype

        native_type_for_subtype(row)
        return row

    def update(self, instance, validated_data):
        preferred = validated_data.pop("ticket_type_default", None)
        category = validated_data.pop("navigation_category", None)
        order = validated_data.pop("navigation_order", None)
        if category is not None or order is not None:
            validated_data["view_settings"] = {
                **instance.view_settings,
                **({"navigation_category": category} if category is not None else {}),
                **({"navigation_order": order} if order is not None else {}),
                **({"internal_correspondence": category == "correspondence"} if category is not None else {}),
            }
        if preferred is not None:
            validated_data["view_settings"] = {
                **validated_data.get("view_settings", instance.view_settings),
                "ticket_type_default": preferred,
            }
        row = super().update(instance, validated_data)
        self._retain_one_default(row, preferred)
        from plane.app.services.entity_issue_types import native_type_for_subtype

        native = native_type_for_subtype(row)
        if native:
            native.name, native.description, native.is_active = row.title, row.description, row.is_active
            native.save()
        return row

    def validate_ticket_type_default(self, value):
        parent = self.initial_data.get("parent") if self.instance is None else self.instance.parent_id
        if (
            value
            and not EntityType.objects.filter(pk=parent, workspace=self.context["workspace"], adapter="ticket").exists()
        ):
            raise serializers.ValidationError("پیش‌فرض ایجاد فقط برای زیرنوع فعال تیکت قابل تنظیم است.")
        return value

    def _retain_one_default(self, row, preferred):
        if preferred:
            for other in EntityType.objects.filter(
                parent_id=row.parent_id, workspace=row.workspace, view_settings__ticket_type_default=True
            ).exclude(pk=row.pk):
                other.view_settings = {**other.view_settings, "ticket_type_default": False}
                other.save(update_fields=["view_settings", "updated_at"])

    class Meta:
        model = EntityType
        fields = (
            "id",
            "code",
            "title",
            "icon",
            "description",
            "is_active",
            "parent",
            "adapter",
            "title_field",
            "numbering",
            "record_permissions",
            "navigation_category",
            "navigation_order",
            "ticket_type_default",
        )
        read_only_fields = ("id", "adapter")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["ticket_type_default"] = instance.view_settings.get("ticket_type_default") is True
        if instance.parent_id and instance.parent.adapter == "ticket":
            from plane.app.services.entity_issue_types import native_type_for_subtype

            native = native_type_for_subtype(instance, create=False)
            data["ticket_type_order"] = native.level if native else None
        data["navigation_category"] = instance.view_settings.get("navigation_category", "")
        data["navigation_order"] = instance.view_settings.get("navigation_order", 0)
        data["internal_correspondence"] = instance.view_settings.get("internal_correspondence") is True
        config = instance.view_settings.get("correspondence")
        if config:
            data["correspondence"] = {key: config.get(key) for key in ("description", "state")}
        return data

    def validate_navigation_category(self, value):
        from plane.app.services.navigation import navigation_document

        categories = {
            row.get("id") for row in navigation_document(self.context["workspace"]).definition.get("categories", [])
        }
        if value and value not in categories:
            raise serializers.ValidationError("تب انتخاب‌شده معتبر نیست.")
        return value

    def validate(self, attrs):
        category = attrs.get("navigation_category")
        if self.instance and category is not None and self.instance.records.exists():
            was_correspondence = self.instance.view_settings.get("internal_correspondence") is True
            will_be_correspondence = category == "correspondence"
            if was_correspondence != will_be_correspondence:
                raise serializers.ValidationError(
                    "دستهٔ درخواست‌های ثبت‌شده را نمی‌توان به مکاتبات داخلی تبدیل کرد یا از آن خارج کرد."
                )
        parent = attrs.get("parent", self.instance.parent if self.instance else None)
        if category == "correspondence" and (parent or self.instance and self.instance.adapter):
            raise serializers.ValidationError("فقط یک نوع درخواست سفارشیِ اصلی را می‌توان به مکاتبات داخلی افزود.")
        if parent and (parent.parent_id or self.instance and parent.id == self.instance.id):
            raise serializers.ValidationError("زیرنوع باید مستقیماً به یک موجودیت اصلی متصل باشد.")
        if self.instance and "parent" in attrs and attrs["parent"] != self.instance.parent:
            raise serializers.ValidationError("موجودیت مادر پس از ایجاد قابل تغییر نیست.")
        permissions = attrs.get("record_permissions", {})
        if not isinstance(permissions, dict) or any(
            key not in {"view", "view_all", "create", "edit", "delete"} or value not in PERMISSION_REGISTRY
            for key, value in permissions.items()
        ):
            raise serializers.ValidationError("کدهای دسترسی رکورد باید از کاتالوگ مجوزهای موجود انتخاب شوند.")
        if (
            self.instance
            and self.instance.adapter
            and "record_permissions" in attrs
            and attrs["record_permissions"] != self.instance.record_permissions
        ):
            raise serializers.ValidationError("سیاست دسترسی مدل سیستمی از سیاست اصلی پروژه پیروی می‌کند.")
        numbering = attrs.get("numbering", {})
        if (
            not isinstance(numbering, dict)
            or not isinstance(numbering.get("prefix", ""), str)
            or len(numbering.get("prefix", "")) > 60
        ):
            raise serializers.ValidationError("پیشوند شماره‌گذاری حداکثر شصت نویسه است.")
        if not isinstance(numbering.get("padding", 5), int) or not 0 <= numbering.get("padding", 5) <= 12:
            raise serializers.ValidationError("تعداد رقم شماره‌گذاری باید بین صفر و دوازده باشد.")
        return attrs


class LookupCategorySerializer(ScopedDefinitionSerializer):
    class Meta:
        model = LookupCategory
        fields = ("id", "code", "title", "description", "is_active", "is_system")
        read_only_fields = ("id", "is_system")


class LookupValueSerializer(ScopedDefinitionSerializer):
    class Meta:
        model = LookupValue
        fields = ("id", "category", "code", "title", "color", "icon", "position", "is_default", "is_active", "parent")
        read_only_fields = ("id",)
        validators = []  # One-default replacement happens under a category lock in the endpoint.

    def validate_color(self, value):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", value):
            raise serializers.ValidationError("رنگ باید در قالب HEX باشد.")
        return value

    def validate(self, attrs):
        active = attrs.get("is_active", self.instance.is_active if self.instance else True)
        if not active and attrs.get("is_default"):
            raise serializers.ValidationError({"is_default": "گزینهٔ غیرفعال نمی‌تواند پیش‌فرض ورودی باشد."})
        if not active and self.instance and self.instance.is_default:
            attrs["is_default"] = False
        if self.instance and "category" in attrs and attrs["category"] != self.instance.category:
            raise serializers.ValidationError("لیست پایه مقدار پس از ایجاد قابل تغییر نیست.")
        category = attrs.get("category", self.instance.category if self.instance else None)
        if (
            category
            and category.code in {"priority", "task-status"}
            and len(attrs.get("code", self.instance.code if self.instance else "")) > 20
        ):
            raise serializers.ValidationError("کد گزینه متصل به مدل سیستمی حداکثر بیست نویسه است.")
        parent = attrs.get("parent", self.instance.parent if self.instance else None)
        seen = {self.instance.id} if self.instance else set()
        while parent:
            if parent.id in seen:
                raise serializers.ValidationError("حلقه والد/فرزند مجاز نیست.")
            seen.add(parent.id)
            parent = parent.parent
        if (
            attrs.get("is_default")
            and attrs.get("is_active", self.instance.is_active if self.instance else True) is False
        ):
            raise serializers.ValidationError("مقدار غیرفعال نمی‌تواند پیش‌فرض باشد.")
        if attrs.get("is_active") is False:
            attrs["is_default"] = False
        return attrs


class FieldDefinitionSerializer(ScopedDefinitionSerializer):
    class Meta:
        model = FieldDefinition
        fields = (
            "id",
            "code",
            "title",
            "kind",
            "help_text",
            "placeholder",
            "config",
            "lookup",
            "relation_entity",
            "is_active",
            "show_in_summary",
            "searchable",
            "filterable",
            "table_visible",
            "used_at",
            "hidden_from_form",
        )
        read_only_fields = ("id", "used_at")

    def validate(self, attrs):
        if (
            self.instance
            and self.instance.used_at
            and any(
                key in attrs and attrs[key] != getattr(self.instance, key)
                for key in ("kind", "lookup", "relation_entity")
            )
        ):
            raise serializers.ValidationError("نوع و منبع فیلدی که داده دارد قابل تغییر نیست؛ فیلد جدید بسازید.")
        if attrs.get("hidden_from_form") and self.instance:
            from plane.app.services.field_lifecycle import assert_can_hide

            assert_can_hide(self.instance)
        if self.instance and (
            hasattr(self.instance, "entitynumberingrule")
            or hasattr(self.instance, "forward_relation")
            or hasattr(self.instance, "reverse_relation")
        ):
            protected = ("code", "kind", "relation_entity")
            config_changed = "config" in attrs and attrs["config"] != self.instance.config
            if config_changed and self.instance.kind == "relation" and isinstance(attrs["config"], dict):
                # Choice visibility is independently configurable; cardinality,
                # graph endpoints and numbering still belong to their designers.
                config_changed = {key: value for key, value in attrs["config"].items() if key != "reference_scope"} != {
                    key: value for key, value in self.instance.config.items() if key != "reference_scope"
                }
            if config_changed or any(key in attrs and attrs[key] != getattr(self.instance, key) for key in protected):
                raise serializers.ValidationError("تنظیمات این ستون از بخش شماره‌گذاری یا ارتباط مدیریت می‌شود.")
        kind = attrs.get("kind", self.instance.kind if self.instance else None)
        config = attrs.get("config", self.instance.config if self.instance else {})
        validate_field_config(kind, config)
        if (
            "config" in attrs
            and config.get("default") is not None
            and not config.get("default_dynamic")
            and not (isinstance(config["default"], dict) and "dynamic" in config["default"])
        ):
            from plane.app.services.entity_rules import normalize

            attrs["config"] = {**config, "default": normalize({"kind": kind, "config": config}, config["default"])}
        lookup = attrs.get("lookup", self.instance.lookup if self.instance else None)
        relation = attrs.get("relation_entity", self.instance.relation_entity if self.instance else None)
        if (
            kind in {"select", "multi_select"}
            and not lookup
            and config.get("provider") not in {"project_states", "work_states"}
        ):
            raise serializers.ValidationError("فیلد انتخابی باید به لیست پایه متصل باشد.")
        if kind == "relation" and not relation:
            raise serializers.ValidationError("موجودیت مقصد ارتباط را انتخاب کنید.")
        if relation and relation.parent_id:
            raise serializers.ValidationError("مقصد ارتباط باید یک موجودیت اصلی باشد.")
        return attrs

    def update(self, instance, validated_data):
        from django.db import transaction

        old = instance.code
        with transaction.atomic():
            row = super().update(instance, validated_data)
            if row.code != old:
                from plane.app.services.field_lifecycle import rename_field_references

                rename_field_references(row, old, row.code)
        return row
