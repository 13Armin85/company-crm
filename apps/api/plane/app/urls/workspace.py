# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path
from plane.app.views.workspace.access_audit import AccessAuditEndpoint
from plane.app.views.workspace.desk_shortcuts import DeskShortcutsEndpoint
from plane.app.views.workspace.ticket_reclaim import TicketReclaimEndpoint
from plane.app.views.workspace.ticket import (
    TicketBulkEndpoint,
    TicketActionCenterEndpoint,
    RoutingRuleOrderEndpoint,
    RoutingRulePreviewEndpoint,
    TicketAutoRouteEndpoint,
    TicketContactEndpoint,
    TicketCoreEndpoint,
    TicketCompletionEndpoint,
    TicketDelayReportEndpoint,
    TicketExtensionDecisionEndpoint,
    TicketExtensionEndpoint,
    TicketExtensionInboxEndpoint,
    TicketExtensionPreviewEndpoint,
    TicketHistoryEndpoint,
    TicketParentEndpoint,
    TicketReferEndpoint,
    TicketReferralResponseEndpoint,
    TicketTargetEndpoint,
    TicketTypeListEndpoint,
    TicketTypeTargetEndpoint,
)
from plane.app.views.workspace.task_history import TaskHistoryEndpoint
from plane.app.views.workspace.support_activity import SupportActivityDetailEndpoint, SupportActivityListEndpoint, SupportActivitySummaryEndpoint
from plane.app.views.workspace.task_table import TaskTableEndpoint
from plane.app.views.workspace.task import TaskNotesEndpoint, TaskNotesReadEndpoint, TaskNoteStatusEndpoint
from plane.app.views.workspace.access import (
    AccessMeEndpoint,
    EffectivePermissionsEndpoint,
    OrganizationPasswordEndpoint,
    OrganizationRemoveUserEndpoint,
    UserExceptionListEndpoint,
    UserExceptionDetailEndpoint,
    UnitDelegateEndpoint,
    AbsenceListEndpoint,
    AbsenceDetailEndpoint,
)


from plane.app.views import (
    UserWorkspaceInvitationsViewSet,
    WorkSpaceViewSet,
    WorkspaceJoinEndpoint,
    WorkSpaceMemberViewSet,
    WorkspaceInvitationsViewset,
    WorkspaceMemberUserEndpoint,
    WorkspaceMemberUserViewsEndpoint,
    WorkSpaceAvailabilityCheckEndpoint,
    UserLastProjectWithWorkspaceEndpoint,
    WorkspaceThemeViewSet,
    WorkspaceUserProfileStatsEndpoint,
    WorkspaceUserActivityEndpoint,
    WorkspaceUserProfileEndpoint,
    WorkspaceUserProfileIssuesEndpoint,
    WorkspaceLabelsEndpoint,
    WorkspaceProjectMemberEndpoint,
    WorkspaceUserPropertiesEndpoint,
    WorkspaceStatesEndpoint,
    WorkspaceEstimatesEndpoint,
    ExportWorkspaceUserActivityEndpoint,
    WorkspaceModulesEndpoint,
    WorkspaceCyclesEndpoint,
    WorkspaceFavoriteEndpoint,
    WorkspaceFavoriteGroupEndpoint,
    WorkspaceDraftIssueViewSet,
    QuickLinkViewSet,
    UserRecentVisitViewSet,
    WorkspaceHomePreferenceViewSet,
    WorkspaceStickyViewSet,
    WorkspaceUserPreferenceViewSet,
    WorkspaceTaskDetailEndpoint,
    WorkspaceTaskListEndpoint,
    OrganizationPermissionDetailEndpoint,
    OrganizationPermissionListEndpoint,
    OrganizationRoleDetailEndpoint,
    OrganizationRoleListEndpoint,
    OrganizationUnitDetailEndpoint,
    OrganizationUnitListEndpoint,
    OrganizationUserProfileEndpoint,
    TicketRoleQueueEndpoint,
    TicketRoleQueueClaimEndpoint,
    TicketRouteEndpoint,
    TicketRoutingRuleListEndpoint,
    TicketRoutingRuleDetailEndpoint,
)


urlpatterns = [
    path("workspaces/<str:slug>/organization/access-log/", AccessAuditEndpoint.as_view(), name="access-audit-log"),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/reclaim/", TicketReclaimEndpoint.as_view()),
    path("workspaces/<str:slug>/desk-shortcuts/", DeskShortcutsEndpoint.as_view()),
    path("workspaces/<str:slug>/support-activities/", SupportActivityListEndpoint.as_view()),
    path("workspaces/<str:slug>/support-activities/summary/", SupportActivitySummaryEndpoint.as_view()),
    path("workspaces/<str:slug>/support-activities/<uuid:activity_id>/", SupportActivityDetailEndpoint.as_view()),
    path("workspaces/<str:slug>/access/me/", AccessMeEndpoint.as_view()),
    path(
        "workspaces/<str:slug>/organization/users/<uuid:user_id>/effective-permissions/",
        EffectivePermissionsEndpoint.as_view(),
    ),
    path("workspaces/<str:slug>/organization/users/<uuid:user_id>/password/", OrganizationPasswordEndpoint.as_view()),
    path(
        "workspaces/<str:slug>/organization/users/<uuid:user_id>/membership/", OrganizationRemoveUserEndpoint.as_view()
    ),
    path("workspaces/<str:slug>/organization/users/<uuid:user_id>/exceptions/", UserExceptionListEndpoint.as_view()),
    path(
        "workspaces/<str:slug>/organization/users/<uuid:user_id>/exceptions/<uuid:exception_id>/",
        UserExceptionDetailEndpoint.as_view(),
    ),
    path("workspaces/<str:slug>/organization/units/<uuid:unit_id>/delegates/", UnitDelegateEndpoint.as_view()),
    path("workspaces/<str:slug>/organization/absences/", AbsenceListEndpoint.as_view()),
    path("workspaces/<str:slug>/organization/absences/<uuid:absence_id>/", AbsenceDetailEndpoint.as_view()),
    path(
        "workspaces/<str:slug>/organization/permissions/",
        OrganizationPermissionListEndpoint.as_view(),
        name="organization-permissions",
    ),
    path(
        "workspaces/<str:slug>/organization/permissions/<uuid:permission_id>/",
        OrganizationPermissionDetailEndpoint.as_view(),
        name="organization-permission-detail",
    ),
    path(
        "workspaces/<str:slug>/organization/roles/",
        OrganizationRoleListEndpoint.as_view(),
        name="organization-roles",
    ),
    path(
        "workspaces/<str:slug>/organization/roles/<uuid:role_id>/",
        OrganizationRoleDetailEndpoint.as_view(),
        name="organization-role-detail",
    ),
    path(
        "workspaces/<str:slug>/organization/units/",
        OrganizationUnitListEndpoint.as_view(),
        name="organization-units",
    ),
    path(
        "workspaces/<str:slug>/organization/units/<uuid:unit_id>/",
        OrganizationUnitDetailEndpoint.as_view(),
        name="organization-unit-detail",
    ),
    path(
        "workspaces/<str:slug>/organization/users/<uuid:user_id>/",
        OrganizationUserProfileEndpoint.as_view(),
        name="organization-user-profile",
    ),
    path(
        "workspaces/<str:slug>/organization/routing-rules/",
        TicketRoutingRuleListEndpoint.as_view(),
        name="ticket-routing-rules",
    ),
    path("workspaces/<str:slug>/organization/routing-rules/order/", RoutingRuleOrderEndpoint.as_view()),
    path("workspaces/<str:slug>/organization/routing-rules/preview/", RoutingRulePreviewEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/core/", TicketCoreEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/completion/", TicketCompletionEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/target/", TicketTargetEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/parent/", TicketParentEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/extension/preview/", TicketExtensionPreviewEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/extension/", TicketExtensionEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/delay-report/", TicketDelayReportEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/contact/", TicketContactEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/refer/", TicketReferEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/referral/respond/", TicketReferralResponseEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/history/", TicketHistoryEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/<uuid:issue_id>/route/", TicketAutoRouteEndpoint.as_view()),
    path("workspaces/<str:slug>/ticket-types/", TicketTypeListEndpoint.as_view()),
    path("workspaces/<str:slug>/ticket-types/<uuid:type_id>/target/", TicketTypeTargetEndpoint.as_view()),
    path("workspaces/<str:slug>/ticket-extensions/inbox/", TicketExtensionInboxEndpoint.as_view()),
    path("workspaces/<str:slug>/tickets/bulk/", TicketBulkEndpoint.as_view()),
    path("workspaces/<str:slug>/ticket-deadlines/action-center/", TicketActionCenterEndpoint.as_view()),
    path("workspaces/<str:slug>/ticket-extensions/<uuid:extension_id>/decide/", TicketExtensionDecisionEndpoint.as_view()),
    path(
        "workspaces/<str:slug>/organization/routing-rules/<uuid:rule_id>/",
        TicketRoutingRuleDetailEndpoint.as_view(),
        name="ticket-routing-rule-detail",
    ),
    path(
        "workspaces/<str:slug>/organization/issues/<uuid:issue_id>/route/",
        TicketRouteEndpoint.as_view(),
        name="ticket-route",
    ),
    path(
        "workspaces/<str:slug>/organization/role-queue/",
        TicketRoleQueueEndpoint.as_view(),
        name="ticket-role-queue",
    ),
    path(
        "workspaces/<str:slug>/organization/role-queue/<uuid:queue_id>/claim/",
        TicketRoleQueueClaimEndpoint.as_view(),
        name="ticket-role-queue-claim",
    ),
    path(
        "workspaces/<str:slug>/tasks/",
        WorkspaceTaskListEndpoint.as_view(),
        name="workspace-tasks",
    ),
    path(
        "workspaces/<str:slug>/tasks/table/",
        TaskTableEndpoint.as_view(),
        name="task-table",
    ),
    path(
        "workspaces/<str:slug>/tasks/history/",
        TaskHistoryEndpoint.as_view(),
        name="personal-task-history",
    ),
    path(
        "workspaces/<str:slug>/tasks/<uuid:task_id>/",
        WorkspaceTaskDetailEndpoint.as_view(),
        name="workspace-task-detail",
    ),
    path(
        "workspaces/<str:slug>/tasks/note-status/", TaskNoteStatusEndpoint.as_view(), name="task-note-status",
    ),
    path(
        "workspaces/<str:slug>/tasks/<uuid:task_id>/notes/read/", TaskNotesReadEndpoint.as_view(), name="task-notes-read",
    ),
    path(
        "workspaces/<str:slug>/tasks/<uuid:task_id>/notes/",
        TaskNotesEndpoint.as_view(),
        name="task-notes",
    ),
    path(
        "workspace-slug-check/",
        WorkSpaceAvailabilityCheckEndpoint.as_view(),
        name="workspace-availability",
    ),
    path(
        "workspaces/",
        WorkSpaceViewSet.as_view({"get": "list", "post": "create"}),
        name="workspace",
    ),
    path(
        "workspaces/<str:slug>/",
        WorkSpaceViewSet.as_view(
            {
                "get": "retrieve",
                "put": "update",
                "patch": "partial_update",
                "delete": "destroy",
            }
        ),
        name="workspace",
    ),
    path(
        "workspaces/<str:slug>/invitations/",
        WorkspaceInvitationsViewset.as_view({"get": "list", "post": "create"}),
        name="workspace-invitations",
    ),
    path(
        "workspaces/<str:slug>/invitations/<uuid:pk>/",
        WorkspaceInvitationsViewset.as_view({"delete": "destroy", "get": "retrieve", "patch": "partial_update"}),
        name="workspace-invitations",
    ),
    # user workspace invitations
    path(
        "users/me/workspaces/invitations/",
        UserWorkspaceInvitationsViewSet.as_view({"get": "list", "post": "create"}),
        name="user-workspace-invitations",
    ),
    path(
        "workspaces/<str:slug>/invitations/<uuid:pk>/join/",
        WorkspaceJoinEndpoint.as_view(),
        name="workspace-join",
    ),
    # user join workspace
    path(
        "workspaces/<str:slug>/members/",
        WorkSpaceMemberViewSet.as_view({"get": "list", "post": "create"}),
        name="workspace-member",
    ),
    path(
        "workspaces/<str:slug>/project-members/",
        WorkspaceProjectMemberEndpoint.as_view(),
        name="workspace-member-roles",
    ),
    path(
        "workspaces/<str:slug>/members/<uuid:pk>/",
        WorkSpaceMemberViewSet.as_view({"patch": "partial_update", "delete": "destroy", "get": "retrieve"}),
        name="workspace-member",
    ),
    path(
        "workspaces/<str:slug>/members/leave/",
        WorkSpaceMemberViewSet.as_view({"post": "leave"}),
        name="leave-workspace-members",
    ),
    path(
        "users/last-visited-workspace/",
        UserLastProjectWithWorkspaceEndpoint.as_view(),
        name="workspace-project-details",
    ),
    path(
        "workspaces/<str:slug>/workspace-members/me/",
        WorkspaceMemberUserEndpoint.as_view(),
        name="workspace-member-details",
    ),
    path(
        "workspaces/<str:slug>/workspace-views/",
        WorkspaceMemberUserViewsEndpoint.as_view(),
        name="workspace-member-views-details",
    ),
    path(
        "workspaces/<str:slug>/workspace-themes/",
        WorkspaceThemeViewSet.as_view({"get": "list", "post": "create"}),
        name="workspace-themes",
    ),
    path(
        "workspaces/<str:slug>/workspace-themes/<uuid:pk>/",
        WorkspaceThemeViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
        name="workspace-themes",
    ),
    path(
        "workspaces/<str:slug>/user-stats/<uuid:user_id>/",
        WorkspaceUserProfileStatsEndpoint.as_view(),
        name="workspace-user-stats",
    ),
    path(
        "workspaces/<str:slug>/user-activity/<uuid:user_id>/",
        WorkspaceUserActivityEndpoint.as_view(),
        name="workspace-user-activity",
    ),
    path(
        "workspaces/<str:slug>/user-activity/<uuid:user_id>/export/",
        ExportWorkspaceUserActivityEndpoint.as_view(),
        name="export-workspace-user-activity",
    ),
    path(
        "workspaces/<str:slug>/user-profile/<uuid:user_id>/",
        WorkspaceUserProfileEndpoint.as_view(),
        name="workspace-user-profile-page",
    ),
    path(
        "workspaces/<str:slug>/user-issues/<uuid:user_id>/",
        WorkspaceUserProfileIssuesEndpoint.as_view(),
        name="workspace-user-profile-issues",
    ),
    path(
        "workspaces/<str:slug>/labels/",
        WorkspaceLabelsEndpoint.as_view(),
        name="workspace-labels",
    ),
    path(
        "workspaces/<str:slug>/user-properties/",
        WorkspaceUserPropertiesEndpoint.as_view(),
        name="workspace-user-filters",
    ),
    path(
        "workspaces/<str:slug>/states/",
        WorkspaceStatesEndpoint.as_view(),
        name="workspace-state",
    ),
    path(
        "workspaces/<str:slug>/estimates/",
        WorkspaceEstimatesEndpoint.as_view(),
        name="workspace-estimate",
    ),
    path(
        "workspaces/<str:slug>/modules/",
        WorkspaceModulesEndpoint.as_view(),
        name="workspace-modules",
    ),
    path(
        "workspaces/<str:slug>/cycles/",
        WorkspaceCyclesEndpoint.as_view(),
        name="workspace-cycles",
    ),
    path(
        "workspaces/<str:slug>/user-favorites/",
        WorkspaceFavoriteEndpoint.as_view(),
        name="workspace-user-favorites",
    ),
    path(
        "workspaces/<str:slug>/user-favorites/<uuid:favorite_id>/",
        WorkspaceFavoriteEndpoint.as_view(),
        name="workspace-user-favorites",
    ),
    path(
        "workspaces/<str:slug>/user-favorites/<uuid:favorite_id>/group/",
        WorkspaceFavoriteGroupEndpoint.as_view(),
        name="workspace-user-favorites-groups",
    ),
    path(
        "workspaces/<str:slug>/draft-issues/",
        WorkspaceDraftIssueViewSet.as_view({"get": "list", "post": "create"}),
        name="workspace-draft-issues",
    ),
    path(
        "workspaces/<str:slug>/draft-issues/<uuid:pk>/",
        WorkspaceDraftIssueViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
        name="workspace-drafts-issues",
    ),
    path(
        "workspaces/<str:slug>/draft-to-issue/<uuid:draft_id>/",
        WorkspaceDraftIssueViewSet.as_view({"post": "create_draft_to_issue"}),
        name="workspace-drafts-issues",
    ),
    # quick link
    path(
        "workspaces/<str:slug>/quick-links/",
        QuickLinkViewSet.as_view({"get": "list", "post": "create"}),
        name="workspace-quick-links",
    ),
    path(
        "workspaces/<str:slug>/quick-links/<uuid:pk>/",
        QuickLinkViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
        name="workspace-quick-links",
    ),
    # Widgets
    path(
        "workspaces/<str:slug>/home-preferences/",
        WorkspaceHomePreferenceViewSet.as_view(),
        name="workspace-home-preference",
    ),
    path(
        "workspaces/<str:slug>/home-preferences/<str:key>/",
        WorkspaceHomePreferenceViewSet.as_view(),
        name="workspace-home-preference",
    ),
    path(
        "workspaces/<str:slug>/recent-visits/",
        UserRecentVisitViewSet.as_view({"get": "list"}),
        name="workspace-recent-visits",
    ),
    path(
        "workspaces/<str:slug>/stickies/",
        WorkspaceStickyViewSet.as_view({"get": "list", "post": "create"}),
        name="workspace-sticky",
    ),
    path(
        "workspaces/<str:slug>/stickies/<uuid:pk>/",
        WorkspaceStickyViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"}),
        name="workspace-sticky",
    ),
    # User Preference
    path(
        "workspaces/<str:slug>/sidebar-preferences/",
        WorkspaceUserPreferenceViewSet.as_view(),
        name="workspace-user-preference",
    ),
]
