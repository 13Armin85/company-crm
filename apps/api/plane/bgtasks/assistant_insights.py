from celery import shared_task
from django.conf import settings

from plane.db.models import Workspace, WorkspaceMember


def active():
    return settings.CRM_ASSISTANT_ENABLED and settings.CRM_ASSISTANT_INSIGHTS_ENABLED


@shared_task(ignore_result=True)
def schedule_assistant_insights():
    if active():
        for workspace_id in Workspace.objects.values_list("id", flat=True).iterator(chunk_size=100):
            refresh_assistant_workspace.delay(str(workspace_id))


@shared_task(ignore_result=True, time_limit=780, soft_time_limit=750)
def refresh_assistant_workspace(workspace_id):
    if not active():
        return
    from plane.app.services.assistant_insights import refresh

    workspace = Workspace.objects.filter(pk=workspace_id).first()
    if workspace is None:
        return
    members = (
        WorkspaceMember.objects.filter(
            workspace=workspace,
            is_active=True,
            member__is_active=True,
            member__is_bot=False,
        )
        .select_related("member")
        .order_by("id")
    )
    for member in members.iterator(chunk_size=100):
        refresh(workspace, member.member)
