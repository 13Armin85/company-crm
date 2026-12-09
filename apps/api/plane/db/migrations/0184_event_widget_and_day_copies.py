import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0183_unprojected_ticket_permission")]

    operations = [
        migrations.AddField(
            model_name="workevent", name="copied_from",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="day_copies", to="db.workevent"),
        ),
        migrations.CreateModel(
            name="WorkEventBookmark",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Created At")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Last Modified At")),
                ("deleted_at", models.DateTimeField(blank=True, null=True, verbose_name="Deleted At")),
                ("id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, primary_key=True, serialize=False, unique=True)),
                ("completed", models.BooleanField(default=False)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="%(class)s_created_by", to=settings.AUTH_USER_MODEL, verbose_name="Created By")),
                ("updated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="%(class)s_updated_by", to=settings.AUTH_USER_MODEL, verbose_name="Last Modified By")),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="event_bookmarks", to="db.workspace")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="event_bookmarks", to=settings.AUTH_USER_MODEL)),
                ("event", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="bookmarks", to="db.workevent")),
            ],
            options={
                "db_table": "crm_work_event_bookmarks",
                "indexes": [models.Index(fields=["workspace", "user", "completed"], name="crm_event_widget_user_idx")],
                "constraints": [
                    models.UniqueConstraint(fields=("workspace", "user", "event"), name="crm_event_bookmark_unique"),
                    models.CheckConstraint(condition=models.Q(completed=True, completed_at__isnull=False) | models.Q(completed=False, completed_at__isnull=True), name="crm_event_bookmark_completion"),
                ],
            },
        ),
    ]
