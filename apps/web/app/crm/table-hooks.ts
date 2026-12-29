import {
  mapIssue,
  mapMember,
  mapOrganizationRole,
  mapProject,
  mapState,
  mapTicketRoutingRule,
  mapWorkspaceTask,
} from "./api";
import type { Absence, PermissionException } from "./access/types";
import type { IssueFilters, ProjectFilters, ProjectTab } from "./filter-rules";
import { usePagedTable } from "./table-query";
import type { Issue } from "./types";
import { ticketTypeQueryValue } from "./ticket-types";

type Paging = { page: number; pageSize: number; enabled?: boolean };
type Raw = Record<string, unknown>;

export const useRolesTable = ({ q, ...paging }: Paging & { q: string }) =>
  usePagedTable({
    key: "organization-roles",
    path: (slug) => `/api/workspaces/${slug}/organization/roles/`,
    params: { q },
    ...paging,
    map: (rows: Raw[]) => rows.map(mapOrganizationRole),
  });

export const useRoutingRulesTable = ({ q, ...paging }: Paging & { q: string }) =>
  usePagedTable({
    key: "ticket-routing-rules",
    path: (slug) => `/api/workspaces/${slug}/organization/routing-rules/`,
    params: { q },
    ...paging,
    map: (rows: Raw[]) => rows.map(mapTicketRoutingRule),
  });

export const useMembersTable = ({ q, accessScope, ...paging }: Paging & { q: string; accessScope?: boolean }) =>
  usePagedTable({
    key: "members",
    path: (slug) => `/api/workspaces/${slug}/members/`,
    params: { q, ...(accessScope ? { scope: "access" } : {}) },
    ...paging,
    map: (rows: Raw[]) => rows.map(mapMember),
  });

export const useAbsencesTable = ({ q, ...paging }: Paging & { q: string }) =>
  usePagedTable<Absence, Absence, { manageable_user_ids: string[] }>({
    key: "absences",
    path: (slug) => `/api/workspaces/${slug}/organization/absences/`,
    params: { q },
    ...paging,
  });

export const useUserExceptionsTable = ({ userId, q, ...paging }: Paging & { userId: string; q: string }) =>
  usePagedTable<PermissionException>({
    key: "user-exceptions",
    path: (slug) => `/api/workspaces/${slug}/organization/users/${userId}/exceptions/`,
    params: { q, active: 1 },
    ...paging,
    enabled: Boolean(userId) && paging.enabled !== false,
  });

export const useProjectsTable = ({
  q,
  tab,
  filters,
  today,
  ...paging
}: Paging & { q: string; tab: ProjectTab; filters: ProjectFilters; today: string }) =>
  usePagedTable<Raw, ReturnType<typeof mapProject>, { tab_counts: Record<ProjectTab, number> }>({
    key: "projects",
    path: (slug) => `/api/workspaces/${slug}/projects/table/`,
    params: {
      q,
      tab,
      today,
      member_ids: filters.memberIds,
      lead_ids: filters.leadIds,
      progress_min: filters.progressMin,
      progress_max: filters.progressMax,
      deadline: filters.deadline,
      due_from: filters.dueFrom,
      due_to: filters.dueTo,
    },
    ...paging,
    map: (rows) => rows.map(mapProject),
  });

export type TaskTableOptions = {
  ticketTypes?: string[];
  workGroup?: "tickets" | "administrative";
  view: "all" | "mine";
  tab: string;
  q: string;
  filters?: IssueFilters;
  today: string;
  preset?: string;
  includeCounts?: boolean;
  countsOnly?: boolean;
  unifiedTabs?: boolean;
  columnFilters?: Record<string, string[]>;
  dashboardFilter?: string;
  dashboardView?: string;
};

/** Revisiting a work filter must validate its cached rows against the server. */
export const WORK_TABLE_REFRESH = { staleTime: 0, refetchOnWindowFocus: true } as const;

export function taskTableParams({
  ticketTypes,
  workGroup,
  view,
  tab,
  q,
  filters,
  today,
  preset,
  includeCounts = true,
  countsOnly = false,
  unifiedTabs = false,
  columnFilters,
  dashboardFilter,
  dashboardView,
}: TaskTableOptions) {
  return {
    ticket_types: ticketTypeQueryValue(ticketTypes),
    work_group: workGroup,
    view,
    tab,
    include_counts: includeCounts,
    counts_only: countsOnly,
    tabs: unifiedTabs ? "unified" : undefined,
    column_filters: columnFilters ? JSON.stringify(columnFilters) : undefined,
    dashboard_filter: dashboardFilter,
    dashboard_view: dashboardView,
    q,
    today,
    statuses: filters?.statuses,
    priorities: filters?.priorities,
    project_ids: filters?.projectIds,
    assignee_ids: filters?.assigneeIds,
    deadline: filters?.deadline,
    due_from: filters?.dueFrom,
    due_to: filters?.dueTo,
    preset: preset && preset !== "all" ? preset : undefined,
  };
}

export function useTasksTable({
  ticketTypes,
  workGroup,
  view,
  tab,
  q,
  filters,
  today,
  preset,
  includeCounts = true,
  countsOnly = false,
  unifiedTabs = false,
  columnFilters,
  dashboardFilter,
  dashboardView,
  ...paging
}: Paging & TaskTableOptions) {
  return usePagedTable<
    {
      kind: "issue" | "task";
      item: Raw & { ticket_date?: string | null; ticket_type?: Issue["ticketType"] };
      deadline?: Issue["deadline"];
      category?: Issue["category"];
    },
    Issue,
    {
      project_states?: Record<string, Raw[]>;
      tab_counts: Record<string, number>;
      stats?: { completed_this_week: number };
      is_admin: boolean;
      preset_counts?: Record<string, number>;
    }
  >({
    key: "issues",
    ...WORK_TABLE_REFRESH,
    refetchInterval: countsOnly ? undefined : 60_000,
    path: (slug) => `/api/workspaces/${slug}/tasks/table/`,
    params: taskTableParams({
      ticketTypes,
      workGroup,
      view,
      tab,
      q,
      filters,
      today,
      preset,
      includeCounts,
      countsOnly,
      unifiedTabs,
      columnFilters,
      dashboardFilter,
      dashboardView,
    }),
    ...paging,
    map: (rows, envelope) => {
      const states = Object.fromEntries(
        Object.entries(envelope.project_states || {}).map(([id, values]) => [id, values.map(mapState)])
      );
      return rows.map((row) => ({
        ...(row.kind === "issue"
          ? mapIssue(row.item, String(row.item.project_id), states[String(row.item.project_id)] ?? [])
          : mapWorkspaceTask(row.item, [])),
        deadline: row.deadline ?? null,
        category: row.category ?? null,
        ticketDate: row.item.ticket_date,
        recordedAfterWork: row.item.recorded_after_work === true,
        ticketType: row.item.ticket_type ?? null,
        hasUnreadNotes: row.item.has_unread_notes === true,
        referralAccess: row.item.referral_access as Issue["referralAccess"],
      }));
    },
  });
}
