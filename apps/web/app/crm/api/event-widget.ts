import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, toastError, toastSuccess, useSlug } from "./client";
import type { WorkEventView } from "./work-calendar";

export interface EventWidgetItem {
  id: string;
  event: WorkEventView;
  completed: boolean;
  completed_at: string | null;
}
export interface EventWidgetPage {
  results: EventWidgetItem[];
  page: number;
  has_more: boolean;
  can_create: boolean;
  time_zone: string;
}

const base = (slug: string) => `/api/workspaces/${slug}/work-calendar/event-list/`;

export function useEventWidget() {
  const slug = useSlug() || "";
  return useInfiniteQuery({
    queryKey: ["work-event-widget", slug],
    enabled: Boolean(slug),
    initialPageParam: 1,
    refetchOnWindowFocus: "always",
    refetchInterval: 15_000,
    queryFn: async ({ pageParam, signal }): Promise<EventWidgetPage> =>
      (await api.get(base(slug), { params: { page: pageParam }, signal })).data,
    getNextPageParam: (last) => (last.has_more ? last.page + 1 : undefined),
  });
}

function useEventWidgetMutation<T>(request: (slug: string, payload: T) => Promise<{ data: unknown }>, success: string) {
  const slug = useSlug() || "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (payload: T) => (await request(slug, payload)).data,
    onSuccess: async () => {
      await Promise.all(
        ["work-event-widget", "work-calendar", "dashboard"].map((key) =>
          client.invalidateQueries({ queryKey: [key, slug] })
        )
      );
      toastSuccess(success);
    },
    onError: (error) => toastError(error, "ثبت تغییر رویداد انجام نشد"),
  });
}

export const useAddEventWidget = () =>
  useEventWidgetMutation(
    (slug, payload: { event_id: string } | { title: string; date: string }) => api.post(base(slug), payload),
    "رویداد در تقویم و ویجت رویدادها ثبت شد"
  );

export const useCompleteEventWidget = () =>
  useEventWidgetMutation(
    (slug, payload: { event_id: string; completed: boolean }) =>
      api.patch(`${base(slug)}${payload.event_id}/`, { completed: payload.completed }),
    "وضعیت رویداد ذخیره شد"
  );
