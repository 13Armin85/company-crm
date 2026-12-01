from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0177_ticket_status_form_binding")]

    operations = [
        migrations.AddField(
            model_name="issue",
            name="progress_percent",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
