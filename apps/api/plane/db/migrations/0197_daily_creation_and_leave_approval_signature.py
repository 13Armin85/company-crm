from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("db", "0196_daily_report_phone_section"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AlterField(model_name="dailyreportitem", name="kind", field=models.CharField(max_length=12, choices=[
            ("done", "انجام‌شده"), ("in_progress", "در حال انجام"), ("phone", "تماس تلفنی"),
            ("created", "ساخت تیکت"), ("blocker", "مانع یا نیاز به کمک"), ("next_step", "گام بعدی"),
        ])),
        migrations.AddField(model_name="leaverequestversion", name="manager_signed_by", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
        migrations.AddField(model_name="leaverequestversion", name="manager_signed_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="leaverequestversion", name="manager_signature", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="manager_used_in", to="db.signatureimage")),
        migrations.AddField(model_name="leaverequestversion", name="approved_document", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="db.fileasset")),
        migrations.AddField(model_name="leaverequestversion", name="approved_document_sha256", field=models.CharField(blank=True, max_length=64)),
    ]
