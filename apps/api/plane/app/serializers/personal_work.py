"""Read-only project-work presentation, independent of HTTP history views."""

from rest_framework import serializers
from plane.db.models import Issue
from .user import UserLiteSerializer
from .state import StateSerializer
from .project import ProjectLiteSerializer
from .work_presentation import WorkNumberListSerializer


class PersonalIssueSerializer(serializers.ModelSerializer):
    work_number = serializers.SerializerMethodField()
    state_detail = StateSerializer(source="state", read_only=True)
    project_detail = ProjectLiteSerializer(source="project", read_only=True)
    created_by_detail = UserLiteSerializer(source="created_by", read_only=True)
    assignee_details = serializers.SerializerMethodField()
    was_assigned_to_me = serializers.BooleanField(read_only=True)
    archived = serializers.SerializerMethodField()

    class Meta:
        model = Issue
        list_serializer_class = WorkNumberListSerializer
        fields = (
            "id",
            "revision",
            "name",
            "sequence_id",
            "work_number",
            "project_id",
            "priority",
            "state_detail",
            "project_detail",
            "assignee_details",
            "created_by",
            "created_by_detail",
            "target_date",
            "completed_at",
            "created_at",
            "updated_at",
            "was_assigned_to_me",
            "archived",
        )
        read_only_fields = fields

    def get_work_number(self, issue):
        numbers = getattr(self, "_work_numbers", None)
        if numbers is not None:
            return numbers.get(issue.id)
        from plane.db.models import EntityRecord

        return (
            EntityRecord.objects.filter(entity__code="ticket", entity__parent__isnull=True, source_id=issue.id)
            .values_list("number", flat=True)
            .first()
        )

    def get_assignee_details(self, issue):
        from plane.app.services.work_recipients import current_recipients

        return UserLiteSerializer(current_recipients(issue), many=True, context=self.context).data

    def get_archived(self, issue):
        return bool(issue.archived_at or issue.project.archived_at)
