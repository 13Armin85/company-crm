from rest_framework.response import Response
from plane.app.views.base import BaseAPIView
from plane.app.services.pwa_installation import claim_install_prompt


class PwaInstallPromptEndpoint(BaseAPIView):
    def post(self, request):
        show = claim_install_prompt(request.user)
        return Response({'show': show}, headers={'Cache-Control':'private, no-store'})
