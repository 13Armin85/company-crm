"""Internal endpoints for the workspace assistant."""

from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from plane.app.services import assistant, assistant_export, assistant_history, assistant_insights
from .entity import EngineAPIView


class AssistantThrottle(UserRateThrottle):
    rate = "24/min"
    scope = "crm_assistant"


class AssistantEndpoint(EngineAPIView):
    throttle_classes = [AssistantThrottle]

    def get(self, request, slug, action):
        workspace = self.workspace(slug)
        if action == "summary":
            return Response(assistant.briefing(workspace, request))
        return Response(
            {
                "capabilities": assistant.capabilities(workspace, request),
                "mode": 'organization' if assistant.assistant_policy.is_admin(request.user, workspace, request) else 'personal',
                "can_insights": assistant_insights.allowed(workspace, request),
            }
        )


class AssistantAskEndpoint(EngineAPIView):
    throttle_classes = [AssistantThrottle]
    parser_classes = [JSONParser]

    def post(self, request, slug):
        workspace = self.workspace(slug)
        assistant.require_enabled(request, workspace)
        try:
            length = int(request.META.get("CONTENT_LENGTH") or "0")
        except ValueError:
            length = -1
        if not 0 <= length <= 8192:
            raise ValidationError("اندازهٔ درخواست دستیار معتبر نیست.")
        data = request.data
        if not isinstance(data, dict) or set(data) - {"question", "context", "page"}:
            raise ValidationError("پارامترهای درخواست دستیار معتبر نیست.")
        question, context, page = data.get("question", ""), data.get("context", ""), data.get("page", 1)
        if (
            not isinstance(question, str)
            or len(question) > 1000
            or not isinstance(context, str)
            or len(context) > 2000
            or type(page) is not int
            or not 1 <= page <= 4000
            or (page > 1 and (question or not context))
        ):
            raise ValidationError("متن، زمینه یا شمارهٔ صفحه معتبر نیست.")
        return Response(assistant.answer(workspace, request, question=question, token=context, page=page))


class AssistantInsightsEndpoint(EngineAPIView):
    throttle_classes = [AssistantThrottle]
    parser_classes = [JSONParser]

    def get(self, request, slug, key=None):
        return Response({"insights": assistant_insights.list_insights(self.workspace(slug), request)})

    def patch(self, request, slug, key):
        if key is None:
            raise ValidationError("شناسهٔ پیشنهاد لازم است.")
        if not isinstance(request.data, dict) or set(request.data) != {"action"}:
            raise ValidationError("درخواست تغییر پیشنهاد معتبر نیست.")
        assistant_insights.transition(self.workspace(slug), request, key, request.data["action"])
        return Response(status=204)


class AssistantExportEndpoint(EngineAPIView):
    throttle_classes = [AssistantThrottle]
    parser_classes = [JSONParser]

    def post(self, request, slug):
        if not isinstance(request.data, dict) or set(request.data) != {"context", "format"}:
            raise ValidationError("درخواست خروجی معتبر نیست.")
        return assistant_export.export(self.workspace(slug), request, request.data["context"], request.data["format"])


class AssistantHistoryEndpoint(EngineAPIView):
    throttle_classes = [AssistantThrottle]
    parser_classes = [JSONParser]

    def get(self, request, slug, identifier=None):
        workspace = self.workspace(slug)
        if identifier is not None:
            return Response(assistant_history.restore(workspace, request, identifier))
        return Response({"items": assistant_history.list_saved(workspace, request)})

    def post(self, request, slug, identifier=None):
        if identifier is not None or not isinstance(request.data, dict) or set(request.data) != {"context"}:
            raise ValidationError("درخواست ذخیرهٔ تحلیل معتبر نیست.")
        return Response(assistant_history.save(self.workspace(slug), request, request.data["context"]), status=201)

    def delete(self, request, slug, identifier=None):
        if identifier is None:
            raise ValidationError("شناسهٔ تحلیل لازم است.")
        assistant_history.delete(self.workspace(slug), request, identifier)
        return Response(status=204)
