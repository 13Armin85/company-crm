from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL), ("db", "0184_event_widget_and_day_copies")]
    operations = [migrations.AddField(model_name="workflowextension", name="recipients", field=models.ManyToManyField(blank=True, related_name="ticket_extension_requests", to=settings.AUTH_USER_MODEL))]
