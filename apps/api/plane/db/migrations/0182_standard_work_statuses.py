from django.db import migrations
from django.utils import timezone

WORK_STATUSES = (
    ("todo", "باز", "unstarted"),
    ("queued", "در صف انجام", "backlog"),
    ("review", "در دست بررسی", "started"),
    ("analysis", "در انتظار تحلیل", "backlog"),
    ("in_progress", "در حال انجام", "started"),
    ("done", "انجام شده", "completed"),
    ("testing", "در حال تست", "started"),
    ("test_failed", "تست شده با خطا", "started"),
    ("test_passed", "تست شده نهایی", "completed"),
    ("not_bug", "عدم اشکال برنامه", "completed"),
    ("blocked", "منتظر جواب", "started"),
    ("duplicate", "تکراری", "cancelled"),
    ("impossible", "غیر قابل انجام", "cancelled"),
    ("closed", "بسته", "completed"),
)


def standardize(apps, schema_editor):
    alias = schema_editor.connection.alias
    Workspace = apps.get_model("db", "Workspace")
    LookupCategory = apps.get_model("db", "LookupCategory")
    LookupValue = apps.get_model("db", "LookupValue")
    Project = apps.get_model("db", "Project")
    State = apps.get_model("db", "State")
    Issue = apps.get_model("db", "Issue")
    legacy = {"todo": "todo", "backlog": "queued", "in progress": "in_progress", "review": "review", "done": "done", "cancelled": "impossible"}
    group_default = {"backlog": "queued", "unstarted": "todo", "started": "in_progress", "completed": "done", "cancelled": "impossible"}
    for workspace in Workspace._base_manager.using(alias).all().iterator():
        category, _ = LookupCategory._base_manager.using(alias).get_or_create(workspace=workspace, code="task-status", defaults={"title": "Status", "is_system": True})
        codes = [item[0] for item in WORK_STATUSES]
        LookupValue._base_manager.using(alias).filter(category=category).exclude(code__in=codes).update(is_active=False)
        for position, (code, title, _) in enumerate(WORK_STATUSES):
            LookupValue._base_manager.using(alias).update_or_create(category=category, code=code, defaults={"title": title, "position": position, "is_active": True})
        Issue._base_manager.using(alias).filter(workspace=workspace, project__isnull=True).exclude(status__in=codes).update(status="todo")
        for project in Project._base_manager.using(alias).filter(workspace=workspace, deleted_at__isnull=True).iterator():
            old = list(State._base_manager.using(alias).filter(project=project, deleted_at__isnull=True).exclude(group="triage"))
            chosen, mapping = set(), {}
            for position, (code, title, group) in enumerate(WORK_STATUSES):
                row = next((state for state in old if state.id not in chosen and state.name == title), None)
                if row is None:
                    row = next((state for state in old if state.id not in chosen and legacy.get(state.name.lower()) == code), None)
                if row is None:
                    row = State._base_manager.using(alias).create(project=project, workspace=workspace, name=title, group=group, color="#64748b", sequence=(position+1)*10000, default=position==0)
                else:
                    chosen.add(row.id)
                    State._base_manager.using(alias).filter(pk=row.id).update(name=title, group=group, sequence=(position+1)*10000, default=position==0)
                mapping[code] = row.id
            for row in old:
                if row.id in chosen:
                    continue
                target = mapping[group_default.get(row.group, "todo")]
                Issue._base_manager.using(alias).filter(state_id=row.id).update(state_id=target)
                State._base_manager.using(alias).filter(pk=row.id).update(deleted_at=timezone.now(), default=False)


class Migration(migrations.Migration):
    dependencies = [("db", "0181_ticket_type_labels")]
    operations = [migrations.RunPython(standardize, migrations.RunPython.noop)]
