from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0185_ticket_extension_recipients"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.AddField(
        model_name="project", name="responsibles",
        field=models.ManyToManyField(blank=True, editable=False, related_name="responsible_projects", to=settings.AUTH_USER_MODEL),
    )]
