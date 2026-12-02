"""One company idle summary per administrator at 08:00 Asia/Tehran."""

from celery import shared_task
from django.utils import timezone
from zoneinfo import ZoneInfo
from plane.db.models import Workspace

@shared_task
def notify_idle_team_managers():
    from plane.app.services.dashboard_team import send_daily_idle_summary
    now = timezone.now()
    if now.astimezone(ZoneInfo("Asia/Tehran")).hour != 8:
        return
    for workspace in Workspace.objects.all().iterator():
        send_daily_idle_summary(workspace, now=now)
