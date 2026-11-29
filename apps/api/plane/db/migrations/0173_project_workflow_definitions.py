from django.db import migrations, models
from django.db.models import Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("db", "0172_workflow_version_settings_snapshot")]
    operations = [
        migrations.AddField(
            model_name="workflowdefinition",
            name="project",
            field=models.ForeignKey(
                null=True, blank=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="ticket_workflow_definitions", to="db.project",
            ),
        ),
        migrations.RemoveConstraint(model_name="workflowdefinition", name="crm_workflow_def_entity_kind"),
        migrations.RemoveConstraint(model_name="workflowdefinition", name="crm_workflow_def_subtype_kind"),
        migrations.AddConstraint(
            model_name="workflowdefinition",
            constraint=models.UniqueConstraint(
                fields=["entity", "kind"],
                condition=Q(subtype__isnull=True, project__isnull=True, deleted_at__isnull=True),
                name="crm_workflow_def_entity_kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="workflowdefinition",
            constraint=models.UniqueConstraint(
                fields=["entity", "subtype", "kind"],
                condition=Q(subtype__isnull=False, project__isnull=True, deleted_at__isnull=True),
                name="crm_workflow_def_subtype_kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="workflowdefinition",
            constraint=models.UniqueConstraint(
                fields=["entity", "project", "kind"],
                condition=Q(subtype__isnull=True, project__isnull=False, deleted_at__isnull=True),
                name="crm_workflow_def_project_kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="workflowdefinition",
            constraint=models.UniqueConstraint(
                fields=["entity", "project", "subtype", "kind"],
                condition=Q(subtype__isnull=False, project__isnull=False, deleted_at__isnull=True),
                name="crm_workflow_def_project_subtype_kind",
            ),
        ),
    ]
