from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('db', '0186_project_responsibles')]
    operations = [
        migrations.AddField(model_name='usernotificationpreference', name='crm_security', field=models.BooleanField(default=True, db_default=True)),
        migrations.AddField(model_name='usernotificationpreference', name='crm_team', field=models.BooleanField(default=True, db_default=True)),
        migrations.AddIndex(model_name='apiactivitylog', index=models.Index(fields=['token_identifier'], name='api_log_token_prefix_idx', opclasses=['varchar_pattern_ops'])),
        migrations.AddIndex(model_name='apiactivitylog', index=models.Index(fields=['-created_at', '-id'], name='api_log_time_id_idx')),
    ]
