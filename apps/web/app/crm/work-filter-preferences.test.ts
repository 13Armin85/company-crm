import { beforeEach, describe, expect, it, vi } from "vitest";
import { readWorkFilters, saveWorkFilters, savedFilterUrl, workFilterKey } from "./work-filter-preferences";
beforeEach(() => {
  const rows = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => rows.get(key) ?? null,
    setItem: (key: string, value: string) => rows.set(key, value),
  });
});
describe("private persistent work filters", () => {
  it("round trips every applied filter, none/all ticket types, columns and view", () => {
    const key = workFilterKey("company", "user", false);
    const value = {
      ...readWorkFilters(key),
      query: "پیگیری",
      tab: "closed",
      view: "board" as const,
      filters: {
        statuses: ["todo"],
        priorities: ["High" as const],
        projectIds: ["project"],
        assigneeIds: ["person"],
        deadline: "with-date" as const,
        dueFrom: "2026-12-01",
        dueTo: "2026-12-26",
      },
      columnFilters: { creator: ["me"], status: ["doing"] },
      url: "ticket_types=__none__&dashboard_filter=overdue",
    };
    saveWorkFilters(key, value);
    expect(readWorkFilters(key)).toEqual(value);
    saveWorkFilters(key, { ...value, url: "" });
    expect(readWorkFilters(key).url).toBe("");
  });
  it("isolates people, workspaces and the two pages", () => {
    const key = workFilterKey("company", "alice", false);
    saveWorkFilters(key, { ...readWorkFilters(key), query: "private" });
    for (const other of [
      workFilterKey("company", "bob", false),
      workFilterKey("other", "alice", false),
      workFilterKey("company", "alice", true),
    ])
      expect(readWorkFilters(other).query).toBe("");
  });
  it("recovers safely from corrupt, blocked or invalid storage", () => {
    localStorage.setItem("key", "broken json");
    expect(readWorkFilters("key").filters.statuses).toEqual([]);
    localStorage.setItem(
      "key",
      JSON.stringify({
        filters: { statuses: [1, "todo"], priorities: ["invalid"], deadline: "invalid" },
        columnFilters: { bad: 123 },
      })
    );
    expect(readWorkFilters("key").filters.deadline).toBe("all");
    expect(readWorkFilters("key").filters.priorities).toEqual([]);
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("quota");
      },
    });
    expect(() => saveWorkFilters("key", readWorkFilters("key"))).not.toThrow();
  });
  it("stores only known filter URL parameters", () => {
    expect(savedFilterUrl(new URLSearchParams("ticket_types=phone&tab=active&token=secret"))).toBe(
      "ticket_types=phone&tab=active"
    );
  });
  it("rejects invalid dates, reversed intervals, obsolete tabs and unsupported column names", () => {
    localStorage.setItem(
      "key",
      JSON.stringify({
        tab: "retired",
        filters: { dueFrom: "2026-02-30", dueTo: "yesterday" },
        columnFilters: { password: ["secret"], priority: ["high"] },
      })
    );
    expect(readWorkFilters("key")).toMatchObject({
      tab: "all",
      filters: { dueFrom: "", dueTo: "" },
      columnFilters: { priority: ["high"] },
    });
    localStorage.setItem("key", JSON.stringify({ filters: { dueFrom: "2026-12-27", dueTo: "2026-01-01" } }));
    expect(readWorkFilters("key").filters).toMatchObject({ dueFrom: "", dueTo: "" });
  });
});
