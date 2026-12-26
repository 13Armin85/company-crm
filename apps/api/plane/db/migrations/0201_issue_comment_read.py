import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("db", "0200_software_ticket_category_titles"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(
        name="IssueCommentRead",
        fields=[
            ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
            ("seen_at", models.DateTimeField(auto_now_add=True)),
            ("comment", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="read_receipts", to="db.issuecomment")),
            ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="note_read_receipts", to=settings.AUTH_USER_MODEL)),
        ],
        options={"db_table": "crm_issue_comment_reads", "constraints": [models.UniqueConstraint(fields=("comment", "user"), name="crm_comment_read_unique")]},
    )]
