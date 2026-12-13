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
  return useMutation({
    mutationFn: async (body: {
      ids: string[];
      action: "refer" | "status";
      user_id?: string;
      status?: string;
      reason?: string;
    }) => (await api.post<{ count: number }>(`/api/workspaces/${slug}/tickets/bulk/`, body, { timeout: 120000 })).data,
    onSuccess: (result) => {
      toastSuccess(`${result.count.toLocaleString("fa-IR")} تیکت به‌روزرسانی شد`);
      void client.invalidateQueries({ predicate: (query) => query.queryKey.includes(slug) });
    },
    onError: (error) => toastError(error, "عملیات گروهی انجام نشد؛ هیچ تغییری ثبت نشد"),
  });
}
