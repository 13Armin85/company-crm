import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LeaveFormValues, LeaveRequestDetail } from "../api/leave";

const state = vi.hoisted(() => ({
  post: vi.fn(),
  patch: vi.fn(),
  invalidate: vi.fn(),
  cache: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));
vi.mock("@tanstack/react-query", () => ({
  useMutation: (options: unknown) => options,
  useQuery: vi.fn(),
  useQueryClient: () => ({ invalidateQueries: state.invalidate, setQueryData: state.cache }),
}));
vi.mock("../api/client", () => ({
  api: { post: state.post, patch: state.patch },
  useSlug: () => "company",
  toastSuccess: state.success,
  toastError: state.error,
}));
import { useCreateLeave, useUpdateLeave } from "../api/leave";
import { emptyForm } from "./model";

type Options = {
  mutationFn: (body: LeaveFormValues & { revision?: number }) => Promise<LeaveRequestDetail>;
  onSuccess: (result: Pick<LeaveRequestDetail, "id" | "revision">) => void;
  onError: (error: Error) => void;
};
beforeEach(() => vi.resetAllMocks());

describe("leave draft persistence", () => {
  it.each(["create", "update"])("%s completes without waiting for unrelated slow refreshes", (kind) => {
    state.invalidate.mockReturnValue(new Promise<void>(() => {}));
    const options = (kind === "create" ? useCreateLeave() : useUpdateLeave("request")) as unknown as Options;
    expect(options.onSuccess({ id: "request", revision: 2 })).toBeUndefined();
    expect(state.cache).toHaveBeenCalledWith(["leave-request", "company", "request"], { id: "request", revision: 2 });
    expect(state.success).toHaveBeenCalledOnce();
    expect(state.invalidate).toHaveBeenCalledWith({ queryKey: ["leave-requests", "company"] });
    expect(state.invalidate).toHaveBeenCalledWith({ queryKey: ["leave-preview", "company"] });
  });
  it("a failed report refresh does not turn a successfully saved draft into a failed save", async () => {
    state.invalidate.mockRejectedValue(new Error("unrelated report unavailable"));
    const options = useCreateLeave() as unknown as Options;
    expect(options.onSuccess({ id: "request", revision: 1 })).toBeUndefined();
    await Promise.resolve();
    expect(state.success).toHaveBeenCalledOnce();
    expect(state.error).not.toHaveBeenCalled();
  });
  it("preserves the server result and revision for create and edit", async () => {
    const body = emptyForm("2027-01-09"),
      result = { id: "request", revision: 1 };
    state.post.mockResolvedValue({ data: result });
    expect(await (useCreateLeave() as unknown as Options).mutationFn(body)).toEqual(result);
    expect(state.post).toHaveBeenCalledWith("/api/workspaces/company/leave/requests/", body);
    state.patch.mockResolvedValue({ data: { ...result, revision: 2 } });
    expect(await (useUpdateLeave("request") as unknown as Options).mutationFn({ ...body, revision: 1 })).toEqual({
      ...result,
      revision: 2,
    });
    expect(state.patch).toHaveBeenCalledWith("/api/workspaces/company/leave/requests/request/", {
      ...body,
      revision: 1,
    });
  });
  it("reports an actual server save failure", () => {
    const error = new Error("save rejected");
    (useCreateLeave() as unknown as Options).onError(error);
    expect(state.error).toHaveBeenCalledWith(error, expect.any(String));
    expect(state.success).not.toHaveBeenCalled();
  });
});
