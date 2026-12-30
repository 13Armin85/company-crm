from django.urls import path
from plane.app.views.workspace.bale import BaleAccountEndpoint, BaleAdminEndpoint, BaleChangesEndpoint

urlpatterns = [
    path("workspaces/<str:slug>/bale/account/", BaleAccountEndpoint.as_view(), name="bale-account"),
    path("workspaces/<str:slug>/bale/changes/", BaleChangesEndpoint.as_view(), name="bale-changes"),
    path("workspaces/<str:slug>/bale/admin/", BaleAdminEndpoint.as_view(), name="bale-admin"),
]
