import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import type { DayPayload } from "../api/reports";
import { useUIStore } from "../store";
import { canKeepSearchResults, useDebouncedValue } from "../table-query";
import type { DashboardPayload, DashboardTab, DashboardWidget, TeamData, UnitReportDay, WidgetType } from "./types";

const base = (slug: string) => `/api/workspaces/${slug}/dashboard/`;

export function useUnitReportDay(date: string, page: number, pageSize: number) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  return useQuery({
    queryKey: ["dashboard-unit-reports", slug, date, page, pageSize],
    enabled: Boolean(slug),
    retry: false,
    queryFn: async ({ signal }): Promise<UnitReportDay> =>
      (await api.get(`${base(slug)}daily-reports/`, { params: { date, page, page_size: pageSize }, signal })).data,
  });
}

export function useUnitReportDetail(date: string, userId: string) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  return useQuery({
    queryKey: ["dashboard-unit-reports", slug, date, userId],
    enabled: Boolean(slug && date && userId),
    retry: false,
    queryFn: async ({ signal }): Promise<DayPayload> =>
      (await api.get(`${base(slug)}daily-reports/${userId}/`, { params: { date }, signal })).data,
  });
}

export function useDashboard(roleId?: string) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  return useQuery({
    queryKey: ["dashboard", slug, roleId || "personal"],
    enabled: Boolean(slug),
    staleTime: 30_000,
    // Layout is configuration. Widget data has its own refresh policy.
    refetchOnWindowFocus: true,
    queryFn: async ({ signal }): Promise<DashboardPayload> =>
      (await api.get(roleId ? `${base(slug)}defaults/${roleId}/` : base(slug), { signal })).data,
  });
}

export function useSaveDashboard(roleId?: string) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const client = useQueryClient();
  return useMutation({
    onMutate: () => client.cancelQueries({ queryKey: ["dashboard", slug] }),
    mutationFn: async (payload: { tabs: DashboardTab[]; revision: number }) =>
      (await api.put(roleId ? `${base(slug)}defaults/${roleId}/` : base(slug), payload)).data as DashboardPayload,
    onSuccess: async (result) => {
      await client.cancelQueries({ queryKey: ["dashboard", slug] });
      client.setQueryData<DashboardPayload>(["dashboard", slug, roleId || "personal"], (current) =>
        current ? { ...current, ...result, default_updated: false } : undefined
      );
    },
  });
}

export function useAddDashboardWidget(roleId?: string) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const client = useQueryClient();
  return useMutation({
    onMutate: () => client.cancelQueries({ queryKey: ["dashboard", slug] }),
    mutationFn: async (payload: { type: WidgetType; tab_id?: string; tabs: DashboardTab[]; revision: number }) =>
      (await api.post(roleId ? `${base(slug)}defaults/${roleId}/widgets/` : `${base(slug)}widgets/`, payload)).data as {
        tabs: DashboardTab[];
        revision: number;
        widget_id: string;
        tab_id: string;
      },
    onSuccess: async (result) => {
      await client.cancelQueries({ queryKey: ["dashboard", slug] });
      client.setQueryData<DashboardPayload>(["dashboard", slug, roleId || "personal"], (current) =>
        current ? { ...current, ...result, default_updated: false } : undefined
      );
    },
  });
}

export function useAddDashboardTab(roleId?: string) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const client = useQueryClient();
  return useMutation({
    onMutate: () => client.cancelQueries({ queryKey: ["dashboard", slug] }),
    mutationFn: async (payload: {
      tabs: DashboardTab[];
      revision: number;
      title?: string;
      copy_id?: string;
      owner?: string;
    }) =>
      (await api.post(roleId ? `${base(slug)}defaults/${roleId}/tabs/` : `${base(slug)}tabs/`, payload)).data as {
        tabs: DashboardTab[];
        revision: number;
        tab_id: string;
      },
    onSuccess: async (result) => {
      await client.cancelQueries({ queryKey: ["dashboard", slug] });
      client.setQueryData<DashboardPayload>(["dashboard", slug, roleId || "personal"], (current) =>
        current ? { ...current, ...result, default_updated: false } : undefined
      );
    },
  });
}

export function useResetDashboard() {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const client = useQueryClient();
  return useMutation({
    onMutate: () => client.cancelQueries({ queryKey: ["dashboard", slug] }),
    mutationFn: async (revision: number) =>
      (await api.delete(base(slug), { data: { revision } })).data as Pick<DashboardPayload, "tabs" | "revision">,
    onSuccess: async (result) => {
      await client.cancelQueries({ queryKey: ["dashboard", slug] });
      client.setQueryData<DashboardPayload>(["dashboard", slug, "personal"], (current) =>
        current ? { ...current, ...result, default_updated: false } : undefined
      );
    },
  });
}

export function useWidgetData(widget: DashboardWidget) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const seconds = Number(widget.config.refresh_seconds || 0);
  return useQuery({
    // Position, size and title do not change the data. Dragging/resizing must
    // not restart a query for every layout update.
    queryKey: ["dashboard-widget", slug, widget.id, widget.type, widget.config],
    enabled: Boolean(slug),
    retry: false,
    refetchInterval: [30, 60, 300].includes(seconds) ? seconds * 1000 : false,
    queryFn: async ({ signal }): Promise<Record<string, unknown>> =>
      (await api.post(`${base(slug)}widgets/data/`, { widget }, { signal })).data,
  });
}

export function useTeamData(options: Record<string, string | boolean>) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const search = useDebouncedValue(String(options.search || ""));
  const params = { ...options, search };
  return useQuery<TeamData>({
    queryKey: ["dashboard-team", slug, params],
    enabled: Boolean(slug),
    placeholderData: (previous, query) =>
      canKeepSearchResults(query?.queryKey, "dashboard-team", slug) ? previous : undefined,
    refetchInterval: 45_000,
    retry: false,
    queryFn: async ({ signal }): Promise<TeamData> => (await api.get(`${base(slug)}team/`, { params, signal })).data,
  });
}

export const dashboardUrl = base;
