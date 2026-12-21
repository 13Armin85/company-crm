"""Software category titles and contextual municipality filter choices."""
import importlib
import json
from copy import deepcopy
from django.apps import apps
from django.db import connection
import pytest
from plane.db.models import EntityType, EntityRecord, FieldDefinition, FormLayout, FormVersion, IssueType, Issue
from plane.app.services.entity_issue_types import DEFAULT_TICKET_TYPES, SOURCE
from .test_ticket_five import org, client_for
from .test_entity_engine import make_entity, create_record

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize('actor', ['admin', 'employee', 'manager'])
@pytest.mark.parametrize('multiple', [False, True])
def test_municipality_filter_matches_display_without_destination_page_permission(org, actor, multiple):
    workspace, admin = org['workspace'], client_for(org['admin'])
    engine = workspace, org['admin'], admin
    target, _ = make_entity(engine, code='filter-city')
    city = create_record(engine, target, {'title': 'شهرداری مرکزی'})
    unlinked = create_record(engine, target, {'title': 'شهرداری خارج از تیکت‌ها'})
    field = FieldDefinition.objects.create(workspace=workspace, code='municipality_filter', title='شهرداری', kind='relation',
        relation_entity=target, config={'multiple':multiple}, filterable=True, table_visible=True)
    root = EntityType.objects.get(workspace=workspace, code='ticket', parent__isnull=True)
    form = FormLayout.objects.get(entity=root)
    schema = deepcopy(form.published.schema)
    schema['sections'][0]['bindings'].append({'field':field.code})
    form.published = FormVersion.objects.create(layout=form, number=form.published.number+1, schema=schema)
    form.save()
    made = admin.post(f'/api/workspaces/{workspace.slug}/engine/entities/ticket/records/', {
        'subtype':'ticket-other', 'values':{'title':'Ticket with city', 'ticket_assignees':[str(org['employee'].pk)],
                                        field.code:[city['id']] if multiple else city['id']},
    },format='json')
    assert made.status_code==201,made.data
    client=client_for(org[actor])
    base=f'/api/workspaces/{workspace.slug}/tasks/table/'
    params={'view':'all','tabs':'unified','tab':'all','include_counts':'false'}
    if actor!='admin':
        # An authorized source row can show the title even when destination records are outside the user's scope.
        response=client.get(f'/api/workspaces/{workspace.slug}/engine/entities/{target.code}/records/')
        assert response.status_code==200
        assert city['id'] not in response.content.decode()
    options=client.get(base,{**params,'options_for':f'engine:{field.code}'})
    assert options.status_code==200,options.data
    choice=next(row for row in options.data['options'] if row['label']=='شهرداری مرکزی')
    assert not any(row['label']=='شهرداری خارج از تیکت‌ها' for row in options.data['options'])
    filtered=client.get(base,{**params,'column_filters':json.dumps({f'engine:{field.code}':[choice['id']]})})
    assert filtered.status_code==200,filtered.data
    assert str(made.data['id']) in filtered.content.decode()
    searched=client.get(base,{**params,'options_for':f'engine:{field.code}','options_q':'مرکزی'})
    assert searched.status_code==200 and searched.data['options']==[choice]
    if actor!='admin':
        from .test_unit_manager_followup import publish
        layout=deepcopy(FormLayout.objects.get(entity=target).published.schema)
        layout['sections'][0]['bindings'][0]['view_roles']=[str(org['admin'].organization_roles.first().role_id)]
        publish(admin,workspace,target,layout)
        denied=client.get(base,{**params,'options_for':f'engine:{field.code}'})
        assert denied.status_code==200,denied.data
        assert 'شهرداری مرکزی' not in str(denied.data)


def test_software_category_migration_renames_in_place_and_is_idempotent(org):
    workspace=org['workspace']
    migration=importlib.import_module('plane.db.migrations.0200_software_ticket_category_titles')
    before={}
    for code,old,title in migration.TITLES:
        native=IssueType.objects.get(workspace=workspace,external_source=SOURCE,external_id=f'ticket-{code}')
        IssueType.objects.filter(pk=native.pk).update(name=old[0])
        subtype=EntityType.objects.get(workspace=workspace,code=f'ticket-{code}')
        EntityType.objects.filter(pk=subtype.pk).update(title=old[0])
        before[code]=(native.pk,subtype.pk)
    with connection.schema_editor() as editor:
        migration.rename(apps,editor)
        migration.rename(apps,editor)
    for code,old,title in migration.TITLES:
        assert IssueType.objects.get(pk=before[code][0]).name==title
        assert EntityType.objects.get(pk=before[code][1]).title==title
        assert dict(DEFAULT_TICKET_TYPES)[code]==title
