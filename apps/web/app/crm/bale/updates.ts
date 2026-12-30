import { useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useUIStore } from "../store";

export const balePath = (slug: string, route: string) => `/api/workspaces/${encodeURIComponent(slug)}/bale/${route}/`;

const affected = {
  event: ["work-calendar", "work-event-details", "work-calendar-pending"],
  report: ["daily-day", "daily-history", "daily-team"],
  leave: ["leave-requests", "leave-request", "leave-history", "leave-preview", "work-calendar"],
  notifications: ["notifications"],
} as const;

type Category = keyof typeof affected;
type Changes = { active: boolean; revisions: Partial<Record<Category, number>> };
let reportEditing = false;

export function protectReportEdits(dirty: boolean) {
  reportEditing = dirty;
}

export function useBaleUpdates(slug: string, allowed: boolean) {
  const client = useQueryClient();
  const seen = useRef<{ slug: string; revisions: Changes["revisions"] } | undefined>(undefined);
  const { data } = useQuery({
    queryKey: ["bale-changes", slug],
    queryFn: async ({ signal }) => (await api.get<Changes>(balePath(slug, "changes"), { signal })).data,
    enabled: Boolean(slug && allowed),
    refetchInterval: (query) => (query.state.data?.active ? 30_000 : false),
    retry: false,
  });
  useEffect(() => {
    if (!allowed || !data?.active) {
      seen.current = undefined;
      return;
    }
    const previous = seen.current;
    seen.current = { slug, revisions: data.revisions };
    if (!previous || previous.slug !== slug) return;
    const keys = new Set<string>();
    for (const kind of Object.keys(affected) as Category[]) {
      if ((data.revisions[kind] ?? 0) > (previous.revisions[kind] ?? 0))
        for (const key of affected[kind]) keys.add(key);
    }
    for (const key of keys) {
      const editing = useUIStore.getState().dirtyForms.length > 0 || (key === "daily-day" && reportEditing);
      void client.invalidateQueries({ queryKey: [key, slug], refetchType: editing ? "none" : "active" });
    }
  }, [allowed, client, data, slug]);
}
