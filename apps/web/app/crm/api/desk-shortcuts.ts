import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, toastError, toastSuccess, useSlug } from "./client";

export type DeskShortcut = { to: string; title: string };
type DeskShortcuts = { items: DeskShortcut[] };

export function useDeskShortcuts(enabled = true) {
  const slug = useSlug();
  const query = useQuery({
    queryKey: ["desk-shortcuts", slug],
    enabled: Boolean(slug) && enabled,
    retry: false,
    staleTime: 10_000,
    refetchOnWindowFocus: "always",
    queryFn: async ({ signal }): Promise<DeskShortcuts> =>
      (await api.get<DeskShortcuts>(`/api/workspaces/${slug}/desk-shortcuts/`, { signal })).data,
  });
  return { ...query, data: query.isError ? undefined : query.data };
}

export function useChangeDeskShortcut() {
  const slug = useSlug();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ item, remove }: { item: DeskShortcut; remove?: boolean }) =>
      (
        await api.request<DeskShortcuts>({
          url: `/api/workspaces/${slug}/desk-shortcuts/`,
          method: remove ? "delete" : "post",
          data: item,
        })
      ).data,
    onSuccess: (data, { remove }) => {
      client.setQueryData(["desk-shortcuts", slug], data);
      toastSuccess(remove ? "از میز کار برداشته شد" : "به میز کار اضافه شد");
    },
    onError: (error) => toastError(error, "ذخیرهٔ تب‌های میز کار انجام نشد"),
  });
}
