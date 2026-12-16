"""Creation defaults use the same status in standalone and visible project scopes."""

from plane.db.models import State


def add_project_defaults(schema, workspace):
    from plane.utils.work_statuses import canonical_status

    fields = [
        field
        for field in schema["fields"]
        if field["config"].get("provider") == "work_states" and schema["defaults"].get(field["code"])
    ]
    if not fields:
        return
    # present_schema already restricts aliases to projects visible to this viewer.
    identifiers = {key for field in fields for key in field["config"].get("condition_aliases", {})}
    states = list(State.objects.filter(workspace=workspace, id__in=identifiers).order_by("sequence", "id"))
    for field in fields:
        value = schema["defaults"][field["code"]]
        semantic = field["config"].get("condition_aliases", {}).get(str(value), value)
        defaults = {"": semantic}
        for state in states:
            if canonical_status(state.name, state.group) == semantic:
                defaults.setdefault(str(state.project_id), str(state.id))
        field["config"]["scope_defaults"] = defaults
