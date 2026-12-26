import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ post: vi.fn(), invalidate: vi.fn(), success: vi.fn(), error: vi.fn() }));
vi.mock("@tanstack/react-query", () => ({
  useMutation: (options: unknown) => options,
  useQuery: vi.fn(),
  useQueryClient: () => ({ invalidateQueries: state.invalidate }),
}));
vi.mock("../api/client", () => ({
  api: { post: state.post },
  useSlug: () => "company",
  toastSuccess: state.success,
  toastError: state.error,
}));
import { useBulkTickets } from "../api/ticket-actions";

type Batch = { ids: string[]; action: "status"; status: string };
type Result = { ids: string[]; count: number };
const mutation = () =>
  useBulkTickets() as unknown as {
    retry: boolean;
    mutationFn: (body: Batch) => Promise<Result>;
    onSuccess: (result: Result) => Promise<void>;
    onError: (error: Error) => Promise<void>;
  };

beforeEach(() => vi.resetAllMocks());

describe("bulk ticket completion", () => {
  it("sends every selected ID in one request with the longer timeout and no retries", async () => {
    const body: Batch = { ids: ["one", "two", "three"], action: "status", status: "done" };
    state.post.mockResolvedValue({ data: { count: 3, ids: ["three", "one", "two"] } });
    expect(await mutation().mutationFn(body)).toEqual({ count: 3, ids: ["three", "one", "two"] });
    expect(state.post).toHaveBeenCalledExactlyOnceWith("/api/workspaces/company/tickets/bulk/", body, {
      timeout: 120000,
    });
    expect(mutation().retry).toBe(false);
  });
  it.each([
    { count: 1, ids: ["one"] },
    { count: 2, ids: ["one", "one"] },
    { count: 2, ids: ["one", "outside"] },
  ])("rejects incomplete or mismatched success replies: %j", async (result) => {
    state.post.mockResolvedValue({ data: result });
    await expect(mutation().mutationFn({ ids: ["one", "two"], action: "status", status: "done" })).rejects.toThrow(
      "کامل نیست"
    );
    expect(state.success).not.toHaveBeenCalled();
  });
  it("keeps completion pending until table refetches finish", async () => {
    let finish!: () => void;
    state.invalidate.mockReturnValue(
      new Promise<void>((resolve) => {
        finish = resolve;
      })
    );
    const completed = mutation().onSuccess({ count: 3, ids: ["one", "two", "three"] });
    expect(state.success).not.toHaveBeenCalled();
    finish();
    await completed;
    expect(state.success).toHaveBeenCalledWith("۳ تیکت به‌روزرسانی شد");
  });
  it("refreshes after an uncertain network failure without claiming that the server rolled back", async () => {
    const error = new Error("network timeout");
    await mutation().onError(error);
    expect(state.invalidate).toHaveBeenCalledOnce();
    expect(state.error.mock.calls[0]?.[1]).not.toContain("هیچ تغییری ثبت نشد");
  });
  it("refreshes affected work without reloading unrelated workspace settings", async () => {
    await mutation().onSuccess({ count: 1, ids: ["one"] });
    const { predicate } = state.invalidate.mock.calls[0][0];
    expect(predicate({ queryKey: ["issues", "company", "page"] })).toBe(true);
    expect(predicate({ queryKey: ["organization-roles", "company"] })).toBe(false);
    expect(predicate({ queryKey: ["issues", "another-company"] })).toBe(false);
  });
});
