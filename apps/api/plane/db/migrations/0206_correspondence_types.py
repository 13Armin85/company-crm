import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0205_issue_recorded_work")]
    operations = [
        migrations.AddField(
            model_name="entityrecord", name="correspondence_settings",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="leavetemplateversion", name="correspondence_type",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="print_templates", to="db.entitytype"),
        ),
        migrations.RemoveConstraint(model_name="leavetemplateversion", name="crm_leave_template_one_active"),
        migrations.AddConstraint(
            model_name="leavetemplateversion",
            constraint=models.UniqueConstraint(fields=["workspace"], condition=models.Q(
                status="active", deleted_at__isnull=True, correspondence_type__isnull=True),
                name="crm_leave_template_one_active"),
        ),
        migrations.AddConstraint(
            model_name="leavetemplateversion",
            constraint=models.UniqueConstraint(fields=["correspondence_type"], condition=models.Q(
                status="active", deleted_at__isnull=True), name="crm_correspondence_one_active"),
        ),
    ]
