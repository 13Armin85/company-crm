from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0170_correspondence_workflow_version")]

    operations = [
        migrations.AddField(
            model_name="usernotificationpreference",
            name="crm_correspondence_action",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="usernotificationpreference",
            name="crm_correspondence_result",
            field=models.BooleanField(default=True),
        ),
    ]
