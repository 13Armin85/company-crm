import { beforeEach, describe, expect, it, vi } from "vitest";
const state = vi.hoisted(() => ({ invalidate: vi.fn() }));
vi.mock("@tanstack/react-query", () => ({
  useMutation: (options: unknown) => options,
  useQuery: vi.fn(),
  useQueryClient: () => ({ invalidateQueries: state.invalidate }),
}));
import { useUpdateIssueStatus } from "./api/issues";
beforeEach(() => vi.resetAllMocks());

describe("work status refresh", () => {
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
