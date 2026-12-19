from copy import deepcopy
from datetime import timedelta
import pytest
from django.utils import timezone
from plane.app.services import ticket_core as core
from plane.app.services.access_control import has_permission
from plane.db.models import EntityType, EntityRecord, FieldDefinition, FormLayout, Issue, OrganizationUnit, OrganizationUnitMember, OrganizationPermission, OrganizationRole, UserOrganizationRole, UserPermissionException
from .test_ticket_five import org, ticket, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def pending(org):
    grant(org["upper"], "Ticket.Extension.Review")
    w, owner, reviewer = org['workspace'], org['employee'], org['upper']
    unit=OrganizationUnit.objects.create(workspace=w,title='مدیریت',manager=org['admin'])
    OrganizationUnitMember.objects.create(unit=unit,user=reviewer)
    issue=ticket(org,owner,status='in_progress',target_minutes=60)
    now=timezone.now()
    Issue.objects.filter(pk=issue.pk).update(target_started_at=now-timedelta(hours=2),target_anchor_at=now-timedelta(hours=2),target_at=now-timedelta(minutes=1),target_calendar={'mode':'elapsed','total':60})
    request=core.request_extension(w,owner,issue.pk,{'minutes':120,'reason':'منتظر پاسخ مشتری','recipient_ids':[str(reviewer.id)]})
    return issue,request,reviewer


def test_selected_reviewer_sees_personal_action_and_can_review_without_workflow_or_general_ticket_access(org):
    w=org['workspace']
    issue,extension,reviewer=pending(org)
    grant(reviewer,'Dashboard.Personal.Manage')
    UserPermissionException.objects.create(workspace=w,user=reviewer,permission=OrganizationPermission.objects.get(workspace=w,code='Issue.View'),effect='DENY')
    UserPermissionException.objects.create(workspace=w,user=reviewer,permission=OrganizationPermission.objects.get(workspace=w,code='Workflow.View'),effect='DENY')
    assert not has_permission(reviewer,w,'Workflow.View')
    client=client_for(reviewer)
    base=f'/api/workspaces/{w.slug}/'
    nav=client.get(base+'navigation/').data
    assert any(item['path']=='/workflow-inbox' for category in nav['categories'] for item in category['items'])
    inbox=client.get(base+'ticket-extensions/inbox/')
    assert inbox.status_code==200,inbox.data
    assert [row['id'] for row in inbox.data]==[str(extension.pk)]
    assert inbox.data[0]['issue_number']
    path=base+f'ticket-extensions/{extension.pk}/decide/'
    review=client.get(path)
    assert review.status_code==200 and review.data['can_decide']
    assert review.data['title']==issue.name
    assert client_for(org['colleague']).get(path).status_code==403
    assert client_for(org['admin']).get(base+'ticket-extensions/inbox/').status_code==403
    approved=client.post(path,{'approve':True,'minutes':180},format='json')
    assert approved.status_code==200,approved.data
    assert client.get(base+'ticket-extensions/inbox/').data==[]
    assert not client.get(path).data['can_decide']


def test_status_after_extension_preserves_private_references_for_receiver_and_all_administrators(org):
    w=org['workspace']
    issue,extension,reviewer=pending(org)
    core.decide_extension(w,reviewer,extension.pk,{'approve':True})
    entity=EntityType.objects.get(workspace=w,code='ticket')
    target=EntityType.objects.create(workspace=w,code='restricted-reference',title='ارتباط خصوصی',record_permissions={'view':'Role.View'})
    linked=EntityRecord.objects.create(workspace=w,entity=target,data={'title':'خصوصی'},created_by=org['admin'])
    FieldDefinition.objects.create(workspace=w,code='private_reference',title='ارتباط خصوصی',kind='relation',relation_entity=target)
    form=FormLayout.objects.get(entity=entity)
    schema=deepcopy(form.published.schema)
    schema['sections'][0]['bindings'].append({'field':'private_reference'})
    form.published.schema=schema;form.published.save()
    row=EntityRecord.objects.get(entity=entity,source_id=issue.pk)
    row.data={**row.data,'private_reference':str(linked.pk)};row.save()
    admin=OrganizationRole.objects.get(workspace=w,system_key='admin')
    UserOrganizationRole.objects.create(workspace=w,user=org['colleague'],role=admin)
    path=f'/api/workspaces/{w.slug}/engine/entities/ticket/records/{issue.pk}/'
    assert not has_permission(org['employee'],w,'Role.View')
    for actor,status in [(org['employee'],'review'),(org['admin'],'in_progress'),(org['colleague'],'done')]:
        issue.refresh_from_db()
        state=core.status_payload(issue,actor)
        assert state['can_change']
        row.refresh_from_db()
        response=client_for(actor).patch(path,{'revision':row.revision,'values':{state['field']:status}},format='json')
        assert response.status_code==200,response.data
        row.refresh_from_db();issue.refresh_from_db()
        assert issue.status==status
        assert row.data['private_reference']==str(linked.pk)
    row.refresh_from_db()
    forbidden=client_for(org['employee']).patch(path,{'revision':row.revision,'values':{'private_reference':str(org['outsider'].pk)}},format='json')
    assert forbidden.status_code==403
