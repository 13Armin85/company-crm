"""Exercise the real Bale migrations on an isolated historical CRM database."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


def test_bale_migrations_are_additive_and_reversible(migration_database):
    before = [("db", "0206_correspondence_types")]
    after = [("db", "0208_bale_delivery_controls")]
    executor = MigrationExecutor(connection)
    executor.migrate(before)
    old = executor.loader.project_state(before).apps
    owner = old.get_model("db", "User").objects.create(email="bale-owner@example.test", username="bale-owner")
    workspace = old.get_model("db", "Workspace").objects.create(owner=owner, name="Historical CRM", slug="historical-crm")
    admin = old.get_model("db", "OrganizationRole").objects.create(workspace=workspace, name="Administrator", system_key="admin")
    notice = old.get_model("db", "Notification").objects.create(
        workspace=workspace, receiver=owner, entity_name="account", sender="crm:login", title="Historical notification",
    )
    executor = MigrationExecutor(connection)
    executor.migrate(after)
    active = executor.loader.project_state(after).apps
    assert active.get_model("db", "RolePermission").objects.filter(role_id=admin.pk, permission__code="Bale.Manage").exists()
    assert not active.get_model("db", "BaleWorkspace").objects.filter(workspace_id=workspace.pk, enabled=True).exists()
    assert active.get_model("db", "Notification").objects.filter(pk=notice.pk, title=notice.title).exists()
    MigrationExecutor(connection).migrate(before)
    assert "db_balebinding" not in connection.introspection.table_names()
    assert old.get_model("db", "Workspace").objects.filter(pk=workspace.pk).exists()
    assert old.get_model("db", "Notification").objects.filter(pk=notice.pk, title=notice.title).exists()
