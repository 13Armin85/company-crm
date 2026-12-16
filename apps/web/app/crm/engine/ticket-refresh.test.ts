import { describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  invalidate: vi.fn((_options: { queryKey: string[]; predicate: (query: { queryKey: string[] }) => boolean }) =>
    Promise.resolve()
  ),
  toast: vi.fn(),
}));
vi.mock("@tanstack/react-query", () => ({
  useMutation: (options: unknown) => options,
  useQuery: vi.fn(),
  useQueryClient: () => ({
    invalidateQueries: state.invalidate,
    getQueryData: () => ({ entities: [{ code: "ticket", adapter: "ticket" }] }),
  }),
}));
vi.mock("../api", () => ({ api: { request: vi.fn() }, errorMessage: () => "" }));
vi.mock("../store", () => ({
  useUIStore: Object.assign((select: (value: object) => unknown) => select({ workspaceSlug: "amard" }), {
    getState: () => ({ toast: state.toast }),
  }),
}));
import { useEngineMutation } from "./api";

describe("deadline form synchronization", () => {
  it("refreshes the ticket card and form together after a normal form save", () => {
    const mutation = useEngineMutation() as unknown as {
      onSuccess: (result: unknown, variables: { path: string }) => void;
    };
    mutation.onSuccess({}, { path: "entities/ticket/records/ticket-id/" });
    for (const key of ["entity-engine", "ticket-core", "ticket-history", "issues"]) {
      expect(state.invalidate).toHaveBeenCalledWith(
        expect.objectContaining({ queryKey: [key, "amard"], predicate: expect.any(Function) })
      );
    }
    const engine = state.invalidate.mock.calls.find(([options]) => options.queryKey[0] === "entity-engine")?.[0];
    expect(engine?.predicate({ queryKey: ["entity-engine", "amard", "records"] })).toBe(true);
    expect(engine?.predicate({ queryKey: ["entity-engine", "amard", "form"] })).toBe(false);
  });
});
