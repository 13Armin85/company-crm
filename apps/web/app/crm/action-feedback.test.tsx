import { renderToStaticMarkup } from "react-dom/server";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  toast: vi.fn(),
  invalidateQueries: vi.fn().mockResolvedValue(undefined),
  setQueriesData: vi.fn(),
}));

vi.mock("@tanstack/react-query", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@tanstack/react-query")>()),
  useQueryClient: () => ({
    invalidateQueries: state.invalidateQueries,
    setQueryData: vi.fn(),
    setQueriesData: state.setQueriesData,
  }),
  useMutation: (options: unknown) => options,
}));
vi.mock("./store", () => ({
  useUIStore: Object.assign(
    (selector: (value: { workspaceSlug: string }) => unknown) => selector({ workspaceSlug: "test" }),
    { getState: () => ({ toast: state.toast }) }
  ),
}));
vi.mock("@headlessui/react", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@headlessui/react")>()),
  Combobox: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  ComboboxInput: () => <input />,
  ComboboxButton: ({ children }: { children: ReactNode }) => <button>{children}</button>,
  ComboboxOptions: ({ children, className }: { children: ReactNode; className: string }) => (
    <div className={className}>{children}</div>
  ),
  ComboboxOption: ({ children, className }: { children: ReactNode; className: string }) => (
    <div className={className}>{children}</div>
  ),
}));

import { useCreateIssue, useUpdateAppearance, useUpdateIssueStatus, useSaveOrganizationRole } from "./api";
import { useAccessMutation } from "./access/api";
import { SearchableSelect } from "@plane/ui";

beforeEach(() => vi.clearAllMocks());

describe("user-facing action feedback", () => {
  it.each([
    ["role permissions", () => useSaveOrganizationRole("test")],
    ["individual access", () => useAccessMutation()],
  ] as const)("reports a rejected %s change once with its Persian validation reason", (_name, hook) => {
    const mutation = hook() as unknown as { onError: (error: unknown) => void };
    mutation.onError({ response: { status: 400, data: { permission_ids: ["مجوز انتخاب‌شده معتبر نیست."] } } });
    expect(state.toast).toHaveBeenCalledTimes(1);
    expect(state.toast).toHaveBeenCalledWith(expect.stringContaining("مجوز انتخاب‌شده معتبر نیست."), "error");
    expect(state.toast.mock.calls[0][0]).toContain("مجوزهای نقش");
  });
  it("confirms a saved role exactly once and refreshes affected permission caches", () => {
    const mutation = useSaveOrganizationRole("test") as unknown as { onSuccess: (role: { id: string }) => void };
    mutation.onSuccess({ id: "role" });
    expect(state.toast).toHaveBeenCalledExactlyOnceWith("نقش سازمانی ذخیره شد");
    expect(state.invalidateQueries).toHaveBeenCalledWith({ queryKey: ["workspace-access", "test"] });
    expect(state.invalidateQueries).toHaveBeenCalledWith({ queryKey: ["user-effective-access", "test"] });
  });
  it.each([
    ["create task", () => useCreateIssue("test")],
    ["change status", () => useUpdateIssueStatus("test")],
    ["save preferences", () => useUpdateAppearance()],
  ] as const)("confirms %s with ordinary user language", async (_name, hook) => {
    const mutation = hook() as unknown as {
      onSuccess: (record: { id: string; revision: number }) => void | Promise<void>;
    };
    await mutation.onSuccess({ id: "ticket", revision: 3 });
    expect(state.toast).toHaveBeenCalledWith("تغییرات با موفقیت انجام شد");
  });
  it("lets narrow status controls open a wider list with single-line options", () => {
    const html = renderToStaticMarkup(
      <SearchableSelect
        label="وضعیت"
        value="started"
        onChange={() => undefined}
        wrapOptions={false}
        options={[{ id: "started", title: "در حال انجام" }]}
      />
    );
    expect(html).toContain("selector-single-options-nowrap");
  });
  it("keeps the existing wrapping behavior for other selectors", () => {
    const html = renderToStaticMarkup(
      <SearchableSelect
        label="کاربر"
        value="user"
        onChange={() => undefined}
        options={[{ id: "user", title: "نام کاربر", description: "توضیح کاربر" }]}
      />
    );
    expect(html).not.toContain("selector-single-options-nowrap");
  });
});
