from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from plane.app.views.workspace.entity import EngineAPIView
from plane.app.views.workspace.ticket import _card
from plane.app.services import ticket_core as core


class TicketReclaimEndpoint(EngineAPIView):
    def post(self, request, slug, issue_id):
        if set(request.data) - {'reason'}:
            raise ValidationError('گیرندهٔ پس‌گرفتن تیکت همیشه خود فرستنده است.')
        workspace = self.workspace(slug)
        core.refer(workspace, request.user, issue_id, {'user_id':str(request.user.id), 'reason':request.data.get('reason') or 'پس گرفتن ارجاع توسط فرستنده'}, request, reclaim=True)
        issue = core.visible_ticket(workspace, request.user, issue_id, request)
        return Response(_card(workspace, request.user, issue, request))
