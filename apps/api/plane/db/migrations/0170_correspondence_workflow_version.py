from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("db", "0169_internal_correspondence_navigation")]

    operations = [
        migrations.AddField(
            model_name="entityrecord",
            name="workflow_version",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="pinned_correspondence_records",
                to="db.workflowversion",
            ),
        ),
    ]
