from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0195_work_event_company_visibility")]
    operations = [
        migrations.AlterField(
            model_name="dailyreportitem",
            name="kind",
            field=models.CharField(
                max_length=12,
                choices=[
                    ("done", "انجام‌شده"),
                    ("in_progress", "در حال انجام"),
                    ("phone", "تماس تلفنی"),
                    ("blocker", "مانع یا نیاز به کمک"),
                    ("next_step", "گام بعدی"),
                ],
            ),
        ),
    ]
