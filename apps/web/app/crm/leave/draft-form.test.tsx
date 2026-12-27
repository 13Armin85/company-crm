import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LeaveRequestDetail } from "../api/leave";

const state = vi.hoisted(() => ({ saving: false }));
vi.mock("../api/leave", async (original) => ({
  ...(await original<typeof import("../api/leave")>()),
  useLeaveMeta: () => ({
    data: {
      today: "2027-01-09",
      has_workflow: false,
      members: [],
      attachment: { max_file_size: 5242880, extensions: ["pdf"] },
    },
  }),
  useLeaveDuration: () => ({ isFetching: true }),
  useCreateLeave: () => ({ isPending: state.saving }),
  useUpdateLeave: () => ({ isPending: state.saving }),
}));
import { NewRequest } from "./requests-page";
import { Editor } from "./request-page";

const current = {
  id: "version",
  number: 1,
  mode: "daily" as const,
  mode_label: "روزانه",
  start_date: "2027-01-09",
  end_date: "2027-01-09",
  start_time: null,
  end_time: null,
  starts_at: "2027-01-09T00:00:00+03:30",
  ends_at: "2027-01-10T00:00:00+03:30",
  period_text: "روز آزمایشی",
  reason: "",
  substitute: null,
  attachments: [],
  duration_days: 1,
  duration_minutes: null,
  duration_text: "۱ روز کاری",
  is_locked: false,
  signed_at: null,
  signed_by: null,
  template: null,
  has_document: false,
  created_at: "2027-01-01T08:00:00+03:30",
};
const detail: LeaveRequestDetail = {
  id: "request",
  number: "LRQ-1",
  status: "draft",
  status_label: "پیش‌نویس",
  revision: 1,
  requester: { id: "owner", name: "کاربر آزمایشی" },
  created_at: current.created_at,
  current,
  versions: [current],
  holder: null,
  is_mine: true,
  workflow: null,
  absence: null,
  cancel_reason: "",
  actions: { can_edit: true, can_new_version: false, can_sign: false, can_cancel: true, sign_blockers: [] },
};
const renderForm = (editing: boolean) =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        {editing ? <Editor detail={detail} onDirtyChange={() => {}} /> : <NewRequest onDone={() => {}} />}
      </MemoryRouter>
    </QueryClientProvider>
  );
beforeEach(() => {
  state.saving = false;
});
describe("leave form submission while duration loads", () => {
  it.each([false, true])("keeps save available during duration preview (editing=%s)", (editing) => {
    const html = renderForm(editing);
    expect(html).toContain("در حال محاسبهٔ مدت");
    const button = html.match(/<button[^>]*type="submit"[^>]*>/)?.[0];
    expect(button).toBeDefined();
    expect(button).not.toContain("disabled");
  });
  it.each([false, true])("blocks another save during the actual write (editing=%s)", (editing) => {
    state.saving = true;
    const html = renderForm(editing);
    expect(html.match(/<button[^>]*type="submit"[^>]*>/)?.[0]).toContain("disabled");
    expect(html).toContain("در حال ذخیرهٔ");
  });
});
