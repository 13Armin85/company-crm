import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api, useCurrentUser } from "../api";
import { tableAccessScope, updateCachedWork } from "../table-cache";
import type { Issue } from "../types";

/** One small, cancellable request per page, never a request per table row. */
export function useWorkNoteStatus(issues: Issue[], slug: string, scope: string) {
  const ids = issues.map((issue) => issue.id).join(",");
  return useQuery({
    queryKey: ["task-note-status", slug, scope, ids],
    enabled: Boolean(slug && scope && ids),
    queryFn: async ({ signal }) => {
      const all = ids.split(",");
      const result: Record<string, boolean> = {};
      for (let offset = 0; offset < all.length; offset += 100) {
        // oxlint-disable-next-line no-await-in-loop -- Bound server load for large pages.
        const response = await api.get<{ results: Record<string, boolean> }>(
          `/api/workspaces/${slug}/tasks/note-status/`,
          { params: { ids: all.slice(offset, offset + 100).join(",") }, signal }
        );
        Object.assign(result, response.data.results);
      }
      return result;
    },
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    retry: false,
    gcTime: 30_000,
  });
}

export function UnreadNoteDot({ unread }: { unread?: boolean }) {
  return unread ? (
    <span className="work-unread-note" role="img" aria-label="یادداشت خوانده‌نشده" title="یادداشت خوانده‌نشده" />
  ) : null;
}

/** A response/prefetch/opened ticket is not a receipt: observe the notes on screen. */
export function useVisibleNoteReceipts(id: string, slug: string, updatedAt: number) {
  const root = useRef<HTMLDivElement>(null);
  const user = useCurrentUser();
  const userId = user.data?.id;
  const client = useQueryClient();
  useEffect(() => {
    const element = root.current;
    if (!element || !userId || !slug || typeof IntersectionObserver === "undefined") return;
    const seen = new Set<string>(),
      visible = new Set<string>();
    let timer: ReturnType<typeof setTimeout> | undefined,
      stopped = false;
    const controller = new AbortController();
    const flush = async () => {
      if (document.hidden || stopped) return;
      const ids = [...visible].filter((value) => !seen.has(value)).slice(0, 100);
      if (!ids.length) return;
      ids.forEach((value) => seen.add(value));
      try {
        const response = await api.post<{ has_unread_notes: boolean }>(
          `/api/workspaces/${slug}/tasks/${id}/notes/read/`,
          { ids },
          { signal: controller.signal }
        );
        if (stopped) return;
        client.setQueryData<{ id: string; is_read?: boolean }[]>(["task-notes", slug, id, userId], (rows) =>
          rows?.map((row) => (ids.includes(row.id) ? { ...row, is_read: true } : row))
        );
        client.setQueriesData({ queryKey: ["issues", slug] }, (value: unknown) =>
          updateCachedWork(value, id, (issue) => ({ ...issue, hasUnreadNotes: response.data.has_unread_notes }))
        );
        await client.invalidateQueries({ queryKey: ["task-note-status", slug] });
        if ([...visible].some((value) => !seen.has(value))) timer = setTimeout(() => void flush(), 400);
      } catch {
        // Keep the indicator unread; the next notes refresh retries visible notes.
        ids.forEach((value) => seen.delete(value));
      }
    };
    const schedule = () => {
      clearTimeout(timer);
      if (!document.hidden) timer = setTimeout(() => void flush(), 400);
    };
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const noteId = (entry.target as HTMLElement).dataset.noteId;
        if (!noteId) continue;
        if (entry.isIntersecting && entry.intersectionRect.height >= Math.min(24, entry.boundingClientRect.height))
          visible.add(noteId);
        else visible.delete(noteId);
      }
      schedule();
    });
    element.querySelectorAll("[data-note-id]").forEach((note) => observer.observe(note));
    document.addEventListener("visibilitychange", schedule);
    return () => {
      stopped = true;
      controller.abort();
      clearTimeout(timer);
      observer.disconnect();
      document.removeEventListener("visibilitychange", schedule);
    };
  }, [client, id, slug, userId, updatedAt]);
  return root;
}

export { tableAccessScope };
