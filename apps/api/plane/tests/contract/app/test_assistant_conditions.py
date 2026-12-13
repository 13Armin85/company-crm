from datetime import timedelta
from types import SimpleNamespace
from copy import deepcopy
import pytest
from django.test import override_settings
from django.utils import timezone
from plane.app.services import assistant, workflow_engine, workflow_actions
from plane.app.services.assistant_language import interpret
from plane.app.services.assistant_query import parse, QueryError
from plane.app.services.entity_rules import condition
from plane.app.services.entity_schema import schema_fields, present_schema
from plane.db.models import EntityType, EntityRecord, Issue, IssueAssignee, IssueType, Project, ProjectMember, State
from .test_ticket_five import org, ticket, grant, client_for
from .test_entity_engine import engine, make_entity, create_record

pytestmark=[pytest.mark.django_db,pytest.mark.contract]


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_natural_concepts_names_and_literal_search_use_real_scoped_data(org):
    w=org['workspace']; actor=org['admin']; req=SimpleNamespace(user=actor)
    p=Project.objects.create(workspace=w,name='شهرسازی',identifier='URB')
    ProjectMember.objects.create(workspace=w,project=p,member=actor)
    org['employee'].display_name='مهندس بهشتیان';org['employee'].save()
    issue=ticket(org,org['employee'],name='بررسی اصفهان',creator=org['employee'])
    for text,key in [('تاخیر','tickets.overdue'),('بیکار','workload.idle'),('کمکاری','workload.decline'),('گلوگاه سازمان','briefing.daily'),('شهرسازی','projects.summary'),('بهشتیان','workload.activity'),('اصفهان','search.content')]:
        result=assistant.answer(w,req,question=text)
        assert result['status'] in {'ok','no_data'},(text,result)
        assert result['intent']==key,(text,result)
    result=assistant.answer(w,req,question='اصفهان')
    assert result['table']['total']==1 and result['table']['rows'][0]['link']==f'/edit/ticket/{issue.pk}'
    assert assistant.answer(w,req,question='همه تیکت ها را حذف کن')['status']=='unsupported'


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_activity_and_automatic_suggestions_cannot_expose_another_person(org):
    w=org['workspace'];viewer=org['employee'];grant(viewer,'Assistant.View','Report.View')
    own=ticket(org,viewer,name='اصفهان شخصی',creator=viewer)
    hidden=ticket(org,org['outsider'],name='اصفهان محرمانه',creator=org['outsider'])
    req=SimpleNamespace(user=viewer)
    result=assistant.answer(w,req,question='فعالیت افراد')
    assert result['status']=='forbidden',result
    assert 'table' not in result
    assert 'outsider' not in str(result)
    result=assistant.answer(w,SimpleNamespace(user=viewer),question='اصفهان')
    assert result['table']['total']==1 and str(hidden.id) not in str(result)
    forbidden=assistant.answer(w,SimpleNamespace(user=viewer),question=f'فعالیت افراد فرد «{org["outsider"].id}»')
    assert forbidden['status']=='forbidden'
    summary=assistant.briefing(w,SimpleNamespace(user=viewer))
    assert summary['mode']=='personal'
    assert {'tickets.overdue','tickets.near_due','daily.missing'} <= {row['key'] for row in summary['metrics']}
    assert not {'workload.idle','workload.decline'} & {row['key'] for row in summary['metrics']}


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_decline_shows_two_equal_period_counts_and_idle_excludes_administrators(org):
    w=org['workspace'];now=timezone.now()
    for days in [9,10,11]:
        issue=ticket(org,org['employee'],creator=org['employee'],status='done')
        Issue.objects.filter(pk=issue.pk).update(completed_at=now-timedelta(days=days))
    result=assistant.answer(w,SimpleNamespace(user=org['admin']),question='کمکاری')
    assert result['status']=='ok',result
    assert result['table']['total']==1
    cells=result['table']['rows'][0]['cells']
    assert cells[0]=='employee' and cells[-3:]==[0,3,-3],cells
    idle=assistant.answer(w,SimpleNamespace(user=org['admin']),question='افراد بیکار')
    assert all(row['cells'][0] != org['admin'].display_name for row in idle['table']['rows'])


def test_project_and_status_conditions_compare_stored_ids_and_frontend_aliases(org):
    w=org['workspace'];root=EntityType.objects.get(workspace=w,code='ticket')
    urban=Project.objects.create(workspace=w,name='شهرسازی',identifier='URB')
    finance=Project.objects.create(workspace=w,name='مالی',identifier='FIN')
    state=State.objects.create(workspace=w,project=urban,name='در حال انجام',group='started')
    _,fields=schema_fields(root)
    status=next(key for key,field in fields.items() if field['config'].get('provider')=='work_states')
    values={'project':str(urban.pk),status:str(state.pk)}
    assert condition({'field':status,'op':'eq','value':'in_progress'},values,fields)
    assert condition({'field':'project','op':'eq','value':str(urban.pk)},values,fields)
    assert not condition({'field':'project','op':'eq','value':str(finance.pk)},values,fields)
    schema=present_schema(root,org['admin'])
    assert next(field for field in schema['fields'] if field['code']==status)['config']['condition_aliases'][str(state.pk)]=='in_progress'


def test_creator_is_immutable_record_context_and_available_as_step_person(org):
    w=org['workspace'];root=EntityType.objects.get(workspace=w,code='ticket')
    issue=ticket(org,org['employee'],creator=org['colleague'])
    row=EntityRecord.objects.get(source_id=issue.pk)
    values=workflow_engine.record_values(root,row,issue)
    assert values['__record_creator']==str(org['colleague'].id)
    fields=workflow_engine.entity_fields(root)
    assert condition({'field':'__record_creator','op':'eq','value':str(org['colleague'].id)},values,fields)
    result=workflow_engine.resolve_assignee({'type':'normal','assignee':{'type':'record_field','field':'__record_creator'}},workspace=w,subject=org['employee'],values=values)
    assert result['assignee'].id==org['colleague'].id
    assert not result['error']


def test_published_workflow_branches_on_urban_and_finance_and_uses_creator(org):
    w=org['workspace'];root=EntityType.objects.get(workspace=w,code='ticket')
    urban=Project.objects.create(workspace=w,name='شهرسازی',identifier='U01')
    finance=Project.objects.create(workspace=w,name='مالی',identifier='F01')
    definition,version=workflow_actions.create_definition(w,org['admin'],{'entity':'ticket','title':'شرط پروژه'})
    graph={'steps':[
        {'code':'start','title':'شروع','type':'start','status_code':'todo','assignee':{'type':'subject'}},
        {'code':'urban','title':'مسیر شهرسازی','type':'normal','status_code':'review','assignee':{'type':'record_field','field':'__record_creator'}},
        {'code':'finance','title':'مسیر مالی','type':'normal','status_code':'analysis','assignee':{'type':'record_field','field':'__record_creator'}},
        {'code':'end','title':'پایان','type':'end','status_code':'done','assignee':{'type':'none'}},
    ],'transitions':[
        {'code':'urban-route','from':'start','to':'urban','label':'شهرسازی','kind':'advance','auto':True,'condition':{'field':'project','op':'eq','value':str(urban.pk)}},
        {'code':'finance-route','from':'start','to':'finance','label':'مالی','kind':'advance','auto':True,'condition':{'field':'project','op':'eq','value':str(finance.pk)}},
        {'code':'urban-end','from':'urban','to':'end','label':'پایان','kind':'end'},
        {'code':'finance-end','from':'finance','to':'end','label':'پایان','kind':'end'},
    ]}
    assert workflow_engine.validate_graph(definition,graph)==[]
    workflow_actions.save_draft(w,org['admin'],version.pk,{'graph':graph})
    workflow_actions.publish(w,org['admin'],version.pk,{})
    for project,branch in [(urban,'urban'),(finance,'finance')]:
        result=workflow_engine.simulate(definition,graph,{'project':str(project.pk),'__record_creator':str(org['colleague'].pk)},subject=org['employee'])
        assert [row['step'] for row in result]==['start',branch,'end'],result
        assert result[1]['assignee']['id']==str(org['colleague'].pk)
    response=client_for(org['admin']).post(f'/api/workspaces/{w.slug}/workflows/versions/{version.pk}/simulate/', {'graph':graph,'subject':str(org['employee'].pk),'values':{'project':str(urban.pk)}},format='json')
    assert response.status_code==200,response.data
    assert response.data['path'][1]['assignee']['id']==str(org['admin'].pk)


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_keyword_search_uses_authorized_custom_record_query(engine):
    workspace,actor,_=engine
    entity,_=make_entity(engine,code='knowledge')
    record=create_record(engine,entity,{'title':'مستندات اصفهان'})
    answer=assistant.answer(workspace,SimpleNamespace(user=actor),question='اصفهان')
    assert answer['status']=='ok',answer
    assert answer['table']['total']==1
    assert answer['table']['rows'][0]['link']==f'/entities/knowledge/{record["id"]}'
