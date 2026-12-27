import { describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ invalidate: vi.fn(), post: vi.fn() }));
vi.mock("@tanstack/react-query", async (original) => ({
  ...(await original<object>()),
  useMutation: (options: unknown) => options,
  useQueryClient: () => ({ invalidateQueries: state.invalidate }),
}));
vi.mock("../api/client", async (original) => ({
  ...(await original<object>()),
  api: { post: state.post },
  toastSuccess: vi.fn(),
  useSlug: () => "amard",
}));
import { useReassignIssue } from "../api/issues";
import { useReferTicket } from "../api/ticket";

describe("current receiver synchronization", () => {
  it("refreshes the table, drawer and full ticket after referral from a work card", () => {
    state.invalidate.mockClear();
    const mutation = useReassignIssue("amard") as unknown as { onSuccess: () => void };
    mutation.onSuccess();
    for (const key of ["issues", "entity-engine", "ticket-core", "ticket-history"])
      expect(state.invalidate).toHaveBeenCalledWith({ queryKey: [key, "amard"] });
    expect(state.invalidate).toHaveBeenCalledWith({ queryKey: ["workflow-record", "amard"] });
  });
  it("refreshes list and record data after referral from the ticket page or drawer", () => {
    state.invalidate.mockClear();
    const mutation = useReferTicket("ticket-one") as unknown as { onSuccess: () => void };
    mutation.onSuccess();
    expect(state.invalidate).toHaveBeenCalledWith({ queryKey: ["entity-engine", "amard"] });
    expect(state.invalidate).toHaveBeenCalledWith({ queryKey: ["issues", "amard"] });
    expect(state.invalidate).toHaveBeenCalledWith({ queryKey: ["workflow-record", "amard"] });
  });
});
