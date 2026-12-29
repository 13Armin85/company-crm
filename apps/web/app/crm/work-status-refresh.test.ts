import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Issue } from "./types";
const state = vi.hoisted(() => ({ invalidate: vi.fn(), post: vi.fn() }));
vi.mock("@tanstack/react-query", () => ({
  useMutation: (options: unknown) => options,
  useQuery: vi.fn(),
  useQueryClient: () => ({ invalidateQueries: state.invalidate }),
}));
vi.mock("./api/client", async (original) => ({
  ...(await original<typeof import("./api/client")>()),
  api: { post: state.post },
}));
import { useUpdateIssueStatus } from "./api/issues";
beforeEach(() => vi.resetAllMocks());

describe("work status refresh", () => {
  it("moves a project card using only a status command and keeps the returned revision and state", async () => {
    state.post.mockResolvedValue({
      data: {
        records: [{ id: "ticket", revision: 6, state_id: "target-state", state_code: "merged", state_name: "مرج شده" }],
      },
    });
    const action = useUpdateIssueStatus("workspace") as unknown as {
      mutationFn: (input: { issue: Issue; status: Issue["status"]; nativeValue: string }) => Promise<Partial<Issue>>;
    };
    const issue = { id: "ticket", projectId: "project", scope: "project", revision: 5 } as Issue;
    const moved = await action.mutationFn({ issue, status: "Done", nativeValue: "target-state" });
    expect(state.post).toHaveBeenCalledExactlyOnceWith("/api/workspaces/workspace/tickets/bulk/", {
      action: "status",
      ids: ["ticket"],
      revisions: { ticket: 5 },
      status: "target-state",
    });
    expect(moved).toMatchObject({ stateId: "target-state", statusCode: "merged", statusLabel: "مرج شده", revision: 6 });
  });

  it("settles after the work page is fresh without waiting for unrelated widgets", async () => {
    let finish!: () => void;
    const table = new Promise<void>((resolve) => {
      finish = resolve;
    });
    state.invalidate.mockImplementation((options: { queryKey?: string[] }) =>
      options.queryKey?.[0] === "issues" ? table : new Promise<void>(() => {})
    );
    const action = useUpdateIssueStatus("workspace") as unknown as { onSettled: () => Promise<void> };
    let settled = false;
    const pending = action.onSettled().then(() => {
      settled = true;
      return undefined;
    });
    await Promise.resolve();
    expect(settled).toBe(false);
    finish();
    await pending;
    expect(settled).toBe(true);
    const engine = state.invalidate.mock.calls.map(([options]) => options).find((options) => options.predicate);
    for (const kind of ["record", "schema", "surface-values", "surface-labels"])
      expect(engine.predicate({ queryKey: ["entity-engine", "workspace", kind] })).toBe(true);
    for (const kind of ["catalog", "surface", "form"])
      expect(engine.predicate({ queryKey: ["entity-engine", "workspace", kind] })).toBe(false);
    expect(engine.predicate({ queryKey: ["entity-engine", "another-workspace", "record"] })).toBe(false);
  });
  it("does not turn a background widget failure into a failed status save", async () => {
    state.invalidate.mockImplementation((options: { queryKey?: string[] }) =>
      options.queryKey?.[0] === "issues" ? Promise.resolve() : Promise.reject(new Error("background refresh failed"))
    );
    const action = useUpdateIssueStatus("workspace") as unknown as { onSettled: () => Promise<void> };
    await expect(action.onSettled()).resolves.toBeUndefined();
  });
});
