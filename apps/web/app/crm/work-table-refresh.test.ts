import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { WORK_TABLE_REFRESH } from "./table-hooks";

describe("fresh work table queries", () => {
  it.each(["all", "mine"])("revalidates a recently cached %s filter and shares unchanged rows", async (view) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
    const key = ["issues", "workspace", "page", { view, q: "filter" }, 1, 25, "user-scope"];
    const initial = {
      rows: [
        { id: "same", title: "same" },
        { id: "changed", title: "before" },
      ],
    };
    client.setQueryData(key, initial);
    const cached = client.getQueryData<typeof initial>(key)!;
    const server = vi.fn(async () => ({
      rows: [
        { id: "same", title: "same" },
        { id: "changed", title: "after" },
      ],
    }));
    const observer = new QueryObserver(client, { queryKey: key, queryFn: server, ...WORK_TABLE_REFRESH });
    const stop = observer.subscribe(() => {});
    try {
      await vi.waitFor(() => expect(observer.getCurrentResult().data?.rows[1].title).toBe("after"));
      expect(server).toHaveBeenCalledTimes(1);
      expect(observer.getCurrentResult().data?.rows[0]).toBe(cached.rows[0]);
      expect(observer.getCurrentResult().data?.rows[1]).not.toBe(cached.rows[1]);
      // Leaving and revisiting this filter within five seconds still asks the server.
      stop();
      const revisit = new QueryObserver(client, { queryKey: key, queryFn: server, ...WORK_TABLE_REFRESH });
      const leave = revisit.subscribe(() => {});
      await vi.waitFor(() => expect(server).toHaveBeenCalledTimes(2));
      leave();
    } finally {
      stop();
      client.clear();
    }
  });
});
