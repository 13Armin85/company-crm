"""Request-local table DTOs reuse member presentation without changing CRUD serializers."""
from rest_framework import serializers
from plane.app.serializers.personal_work import PersonalIssueSerializer
from plane.app.serializers.workspace_task import WorkspaceTaskSerializer
from plane.app.serializers.user import UserLiteSerializer
from .work_recipients import current_recipients


class TablePeople:
    def __init__(self):
        self.serializer = UserLiteSerializer()
        self.values = {}

    def present(self, user):
        if user.pk not in self.values:
            self.values[user.pk] = self.serializer.to_representation(user)
        return self.values[user.pk]


class TablePersonField(serializers.Field):
    def to_representation(self, value):
        return self.context["table_people"].present(value)


class TableRecipientMixin:
    def get_assignee_details(self, issue):
        people = self.context["table_people"]
        return [people.present(user) for user in current_recipients(issue)]


class ProjectTableSerializer(TableRecipientMixin, PersonalIssueSerializer):
    created_by_detail = TablePersonField(source="created_by", read_only=True)


class StandaloneTableSerializer(TableRecipientMixin, WorkspaceTaskSerializer):
    assignee_detail = TablePersonField(source="assignee", read_only=True)
    created_by_detail = TablePersonField(source="created_by", read_only=True)
