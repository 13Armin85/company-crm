from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0178_issue_progress_percent")]

    operations = [
        migrations.AddField(
            model_name="dailyreportitem",
            name="start_time",
            field=models.TimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="dailyreportitem",
            name="end_time",
            field=models.TimeField(blank=True, null=True),
        ),
    ]
