"""Read-only presentation of actual decisions and the step entries they produced."""
from plane.db.models import WorkflowStepRun, WorkflowVersion, User, State, FieldDefinition
from plane.utils.work_statuses import WORK_STATUSES
from uuid import UUID


def display_value(value, states):
    if value is None or value == '':
        return 'ثبت نشده'
    if isinstance(value, bool):
        return 'بله' if value else 'خیر'
    if isinstance(value, list):
        return '، '.join(display_value(item, states) for item in value) or 'بدون انتخاب'
    if isinstance(value, dict):
        return 'اطلاعات ساختاری ثبت‌شده'
    text = str(value)
    if text in states:
        return states[text]
    try:
        UUID(text)
        return 'گزینهٔ ثبت‌شده'
    except (ValueError, TypeError):
        return text.translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))


def enrich_history(instance, entries):
    from . import workflow_engine as engine
    runs = list(WorkflowStepRun.objects.filter(instance__entity=instance.entity, instance__record_id=instance.record_id).select_related('assignee').order_by('created_at', 'id'))
    users = {str(user.id): user for user in User.objects.filter(id__in={identifier for run in runs for identifier in (run.candidate_ids or [])})}
    graphs = {(row.definition_id, row.number): engine.steps_of(row.graph) for row in WorkflowVersion.objects.filter(definition__instances__entity=instance.entity, definition__instances__record_id=instance.record_id).distinct()}
    decisions = {str(row.id): row for row in instance.decisions.model.objects.filter(instance__entity=instance.entity, instance__record_id=instance.record_id).select_related('instance', 'step_run')}
    seen = set()
    codes = {code for entry in entries for code in (entry.get('changed_values') or {})}
    titles = dict(FieldDefinition.objects.filter(workspace=instance.workspace, code__in=codes).values_list('code', 'title'))
    states = {code: title for code, title, _ in WORK_STATUSES}
    identifiers = set()
    for entry in entries:
        for change in (entry.get('changed_values') or {}).values():
            for value in (change.values() if isinstance(change, dict) else []):
                try:
                    identifiers.add(UUID(str(value)))
                except (ValueError, TypeError):
                    pass
    states.update({str(key): title for key, title in State.objects.filter(workspace=instance.workspace, id__in=identifiers).values_list('id', 'name')})
    result = []
    for entry in entries:
        # Only duplicate identities are removed. Repeated approvals/returns at different times are real history.
        if entry['id'] in seen:
            continue
        seen.add(entry['id'])
        decision = decisions[entry['id']]
        steps = graphs.get((decision.instance.definition_id, decision.version_number), {})
        entry['from_title'] = steps.get(entry['from_step'], {}).get('title') or ('مرحلهٔ قبلی' if entry['from_step'] else '')
        entry['to_title'] = steps.get(entry['to_step'], {}).get('title') or ('مرحلهٔ مقصد' if entry['to_step'] else '')
        destination = next((run for run in runs if run.instance_id == decision.instance_id and run.step_code == entry['to_step'] and run.created_at >= decision.created_at), None) if entry['to_step'] else None
        if destination:
            entry['assignment'] = {
                'at_text': engine.fa_moment(destination.entered_at, instance.workspace),
                'people': [engine._person(destination.assignee)] if destination.assignee_id else [engine._person(users[str(value)]) for value in (destination.candidate_ids or []) if str(value) in users],
                'ended': destination.completed_at is not None,
                'completed_text': engine.fa_moment(destination.completed_at, instance.workspace),
                'terminal': steps.get(destination.step_code, {}).get('type') == 'end',
            }
            recorded_holder = next(((item.data or {}).get('holder') for item in decisions.values() if item.step_run_id == destination.id and item.kind != 'reassign' and (item.data or {}).get('holder')), None)
            if recorded_holder:
                entry['assignment']['people'] = recorded_holder
            # Reassignment mutates a run's holder; don't pretend the final holder
            # was its original recipient when no historical snapshot exists.
            reassignment = next((item for item in decisions.values() if item.step_run_id == destination.id and item.kind == 'reassign'), None)
            if reassignment:
                before = (reassignment.data or {}).get('before') or {}
                entry['assignment']['people'] = [before['assignee']] if before.get('assignee') else []
        entry['holder'] = (entry.get('data') or {}).get('holder')
        entry['changes'] = [{'code': code, 'title': titles.get(code) or 'فیلد فرم', 'before': display_value(value.get('before'), states), 'after': display_value(value.get('after'), states)} for code, value in (entry.get('changed_values') or {}).items() if isinstance(value, dict) and value.get('before') != value.get('after')]
        result.append(entry)
    return result
