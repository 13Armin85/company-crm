/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { index, layout, route } from "@react-router/dev/routes";
import type { RouteConfig } from "@react-router/dev/routes";

/**
 * Main Routes Configuration
 * This file serves as the entry point for the route configuration.
 *
 * Every route nests under the pathless app/layout.tsx shell; root.tsx stays
 * shell-thin (see the note in app/root.tsx).
 */
const crmPages: RouteConfig = [
  index("./crm/pages/home.tsx"),
  route("projects", "./crm/pages/projects.tsx"),
  route("projects/:id", "./crm/pages/project-detail.tsx"),
  route("issues", "./crm/pages/issues.tsx"),
  route("my-work", "./crm/pages/my-work.tsx"),
  route("inbox", "./crm/pages/inbox.tsx"),
  route("calendar", "./crm/pages/calendar.tsx"),
  route("workflow-inbox", "./crm/workflow/inbox-page.tsx"),
  route("correspondence/:scope?", "./crm/correspondence/page.tsx"),
  route("team", "./crm/pages/team.tsx"),
  route("team/:userId", "./crm/pages/user-profile.tsx"),
  route("organization", "./crm/pages/organization.tsx"),
  route("roles", "./crm/pages/roles.tsx"),
  route("roles/:roleId/permissions", "./crm/pages/role-permissions.tsx"),
  route("routing", "./crm/pages/routing.tsx"),
  route("help", "./crm/pages/help.tsx"),
  route("absences", "./crm/pages/absences.tsx"),
  route("leave-requests", "./crm/leave/requests-page.tsx"),
  route("leave-requests/:id", "./crm/leave/request-page.tsx"),
  route("leave-templates", "./crm/leave/templates-page.tsx"),
  route("signatures", "./crm/leave/signatures-page.tsx"),
  route("portal-settings", "./crm/pages/portal-settings.tsx"),
  route("portal-settings/requests/:id", "./crm/pages/portal-requests.tsx"),
  // Ticket 8: daily reports and reports.
  route("daily-report", "./crm/daily-report/daily-report-page.tsx"),
  route("daily-report/team", "./crm/daily-report/team-page.tsx"),
  route("support-activities", "./crm/support-activity/page.tsx"),
  route("daily-report/settings", "./crm/daily-report/settings-page.tsx"),
  route("reports", "./crm/reports/reports-page.tsx"),
  route("assistant", "./crm/assistant/page.tsx"),
  route("reports/source/:code", "./crm/reports/report-page.tsx", { id: "report-source" }),
  route("reports/saved/:id", "./crm/reports/report-page.tsx", { id: "report-saved" }),
  route("settings", "./crm/pages/settings.tsx"),
  route("settings/engine", "./crm/engine/settings-page.tsx"),
  route("entities", "./crm/engine/entity-directory.tsx"),
  route("entities/:code", "./crm/engine/entity-records.tsx"),
  route("entities/:code/:recordId", "./crm/engine/entity-record.tsx"),
  route("edit/:code/:recordId", "./crm/engine/native-form-page.tsx"),
  route("*", "./crm/pages/not-found.tsx"),
];

export default [
  route("login", "./crm/pages/auth.tsx"),
  // Ticket 7: the customer portal has its own layouts and never mounts the CRM shell.
  layout("./portal/public-layout.tsx", [
    route("portal/login", "./portal/pages/login.tsx"),
    route("portal/setup", "./portal/pages/setup.tsx"),
  ]),
  layout("./portal/layout.tsx", [
    route("portal", "./portal/pages/requests.tsx"),
    route("portal/new", "./portal/pages/new-request.tsx"),
    route("portal/requests/:id", "./portal/pages/request.tsx"),
    route("portal/settings", "./portal/pages/settings.tsx"),
  ]),
  layout("./crm/layout.tsx", [
    ...crmPages,
    route("sections/:category", "./crm/category-layout.tsx", [
      index("./crm/pages/category.tsx"),
      ...crmPages
        .filter((entry) => entry.path !== undefined)
        .map((entry) => Object.assign({}, entry, { id: `category:${entry.id ?? entry.file}` })),
    ]),
  ]),
] satisfies RouteConfig;
