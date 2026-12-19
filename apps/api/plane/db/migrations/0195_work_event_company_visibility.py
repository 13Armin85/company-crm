from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0194_restore_retired_status_default")]
    operations = [
        migrations.AddField(
            model_name="workevent",
            name="visibility",
            field=models.CharField(
                max_length=10,
                choices=[("personal", "شخصی"), ("company", "شرکت")],
                default="personal",
                db_default="personal",
            ),
        )
    ]
