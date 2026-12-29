from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0204_ticket_labels_and_phone_date")]

    operations = [
        migrations.AddField(
            model_name="issue", name="recorded_work",
            field=models.JSONField(blank=True, default=dict, db_default={}, editable=False),
        ),
    ]
