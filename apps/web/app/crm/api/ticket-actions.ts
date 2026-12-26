import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, useSlug, toastError, toastSuccess } from "./client";

export type OverdueTicket = { id: string; number: string; title: string; target_at: string | null };

export function useTicketActionCenter(enabled = true) {
  const slug = useSlug();
  return useQuery({
    queryKey: ["ticket-action-center", slug],
    enabled: Boolean(slug) && enabled,
    staleTime: 15000,
    refetchInterval: enabled ? 30000 : false,
    refetchIntervalInBackground: false,
    queryFn: async ({ signal }) =>
      (
        await api.get<{
          admins: { id: string; title: string }[];
          overdue: OverdueTicket[];
        }>(`/api/workspaces/${slug}/ticket-deadlines/action-center/`, { signal })
      ).data,
  });
}

export function useBulkTickets() {
  const slug = useSlug();
  const client = useQueryClient();
  const refresh = () =>
    client.invalidateQueries({
      predicate: (query) =>
        query.queryKey.includes(slug) &&
        [
          "issues",
          "entity-engine",
          "ticket-core",
          "ticket-history",
          "ticket-action-center",
          "workflow-record",
          "workflow-inbox",
          "workflow-instances",
          "dashboard-team",
          "notifications",
        ].includes(String(query.queryKey[0])),
    });
  return useMutation({
    retry: false,
    mutationFn: async (body: {
      ids: string[];
      action: "refer" | "status";
      user_id?: string;
      status?: string;
      reason?: string;
    }) => {
      const result = (
        await api.post<{ count: number; ids: string[] }>(`/api/workspaces/${slug}/tickets/bulk/`, body, {
          timeout: 120000,
        })
      ).data;
      const expected = new Set(body.ids);
      if (
        result.count !== expected.size ||
        !Array.isArray(result.ids) ||
        result.ids.length !== expected.size ||
        new Set(result.ids).size !== expected.size ||
        result.ids.some((id) => !expected.has(id))
      )
        throw new Error("پاسخ عملیات گروهی کامل نیست؛ وضعیت جدول را تازه‌سازی کنید.");
      return result;
    },
    onSuccess: async (result) => {
      await refresh();
      toastSuccess(`${result.count.toLocaleString("fa-IR")} تیکت به‌روزرسانی شد`);
    },
    onError: async (error) => {
      await refresh();
      toastError(error, "تأیید عملیات گروهی دریافت نشد؛ وضعیت جدول را تازه‌سازی کنید.");
    },
  });
}
