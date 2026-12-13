from django.urls import path

from plane.app.views.workspace.assistant import (
    AssistantAskEndpoint,
    AssistantEndpoint,
    AssistantExportEndpoint,
    AssistantHistoryEndpoint,
    AssistantInsightsEndpoint,
)

base = "workspaces/<str:slug>/assistant/"
urlpatterns = [
    path(f"{base}capabilities/", AssistantEndpoint.as_view(), {"action": "capabilities"}),
    path(f"{base}summary/", AssistantEndpoint.as_view(), {"action": "summary"}),
    path(f"{base}ask/", AssistantAskEndpoint.as_view()),
    path(f"{base}export/", AssistantExportEndpoint.as_view()),
    path(f"{base}conversations/", AssistantHistoryEndpoint.as_view()),
    path(f"{base}conversations/<uuid:identifier>/", AssistantHistoryEndpoint.as_view()),
    path(f"{base}insights/", AssistantInsightsEndpoint.as_view(), {"key": None}),
    path(f"{base}insights/<str:key>/", AssistantInsightsEndpoint.as_view()),
]
