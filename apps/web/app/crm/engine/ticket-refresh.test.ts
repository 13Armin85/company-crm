import { describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ invalidate: vi.fn(() => Promise.resolve()), toast: vi.fn() }));
vi.mock("@tanstack/react-query", () => ({
  useMutation: (options: unknown) => options,
  useQuery: vi.fn(),
  useQueryClient: () => ({ invalidateQueries: state.invalidate }),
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
    const mutation = useEngineMutation() as unknown as { onSuccess: () => void };
    mutation.onSuccess();
    for (const key of ["entity-engine", "ticket-core", "ticket-history", "issues"]) {
      expect(state.invalidate).toHaveBeenCalledWith({ queryKey: [key, "amard"] });
    }
  });
});
