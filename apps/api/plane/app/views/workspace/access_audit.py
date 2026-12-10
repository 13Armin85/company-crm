import json
from uuid import UUID
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from plane.app.views.base import BaseAPIView
from plane.app.permissions.crm import require_permission
from plane.app.services.access_audit import ACTIONS, event_payload
from plane.db.models import APIActivityLog, Workspace, User


class AccessAuditEndpoint(BaseAPIView):
    @require_permission('Access.Audit.View')
    def get(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        rows = APIActivityLog.objects.filter(token_identifier__startswith=f'crm:{workspace.id}:')
        # Exclude security/password events and all general API request logs.
        match = Q(pk__in=[])
        for action in ACTIONS:
            match |= Q(body__contains='"action": "'+action+'"')
        rows = rows.filter(match)
        term = request.query_params.get('q', '').strip()[:100]
        actor = request.query_params.get('actor')
        action = request.query_params.get('action')
        if actor:
            try: actor = str(UUID(actor))
            except ValueError: raise ValidationError({'actor': 'شناسه نامعتبر است.'})
            rows = rows.filter(token_identifier=f'crm:{workspace.id}:{actor}')
        if action:
            if action not in ACTIONS: raise ValidationError({'action': 'نوع رویداد نامعتبر است.'})
            rows = rows.filter(body__contains='"action": "'+action+'"')
        if term:
            people = list(User.objects.filter(Q(display_name__icontains=term) | Q(username__icontains=term), member_workspace__workspace=workspace).values_list('id', flat=True)[:100])
            query = Q(body__icontains=term)
            for person in people: query |= Q(token_identifier=f'crm:{workspace.id}:{person}') | Q(body__contains=str(person))
            rows = rows.filter(query)
        cursor = request.query_params.get('before')
        if cursor:
            try:
                if len(cursor) > 200: raise ValueError()
                value = json.loads(cursor); stamp, identifier = parse_datetime(value['at']), UUID(value['id'])
                if stamp is None or timezone.is_naive(stamp): raise ValueError()
            except (ValueError, TypeError, KeyError):
                raise ValidationError({'before': 'نشانگر صفحه نامعتبر است.'})
            rows = rows.filter(Q(created_at__lt=stamp) | Q(created_at=stamp, id__lt=identifier))
        selected = list(rows.select_related('created_by').order_by('-created_at', '-id')[:51])
        page = selected[:50]
        actor_ids = []
        for row in page:
            try: actor_ids.append(UUID(row.token_identifier.rsplit(':', 1)[-1]))
            except ValueError: pass
        actors = {str(user.id): user.display_name or user.username for user in User.objects.filter(pk__in=actor_ids)}
        events = [event for row in page if (event := event_payload(row, actors))]
        from plane.db.models import OrganizationRole, OrganizationUnit, Project
        for kind, model, name in [('role',OrganizationRole,'name'),('user',User,'display_name'),('unit',OrganizationUnit,'title'),('project',Project,'name')]:
            identifiers = []
            for event in events:
                if event['subject']['kind'] == kind and event['subject']['name'] == event['subject']['id']:
                    try: identifiers.append(UUID(event['subject']['id']))
                    except (ValueError,TypeError,AttributeError): pass
            if not identifiers: continue
            scope = {'member_workspace__workspace':workspace} if kind == 'user' else {'workspace':workspace}
            names = {str(identifier):title for identifier,title in model.objects.filter(pk__in=identifiers,**scope).values_list('id',name).distinct()}
            for event in events:
                if event['subject']['kind'] == kind and event['subject']['id'] in names:
                    event['subject']['name'] = names[event['subject']['id']]
        next_cursor = json.dumps({'at': page[-1].created_at.isoformat(), 'id': str(page[-1].id)}) if len(selected)>50 else None
        return Response({'results': events, 'next_cursor': next_cursor, 'server_now': timezone.now().isoformat(), 'actions': ACTIONS}, headers={'Cache-Control': 'private, no-store'})
