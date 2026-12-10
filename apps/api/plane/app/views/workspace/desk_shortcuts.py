from rest_framework.response import Response
from plane.app.views.workspace.entity import EngineAPIView
from plane.app.services.surface_config import member_workspace
from plane.app.services.desk_shortcuts import saved_shortcuts, change_shortcut


class DeskShortcutsEndpoint(EngineAPIView):
    def get(self, request, slug):
        return Response({'items': saved_shortcuts(request, member_workspace(request, slug))}, headers={'Cache-Control':'private, no-store'})

    def post(self, request, slug):
        return Response({'items': change_shortcut(request, member_workspace(request, slug))})

    def delete(self, request, slug):
        return Response({'items': change_shortcut(request, member_workspace(request, slug), remove=True)})
