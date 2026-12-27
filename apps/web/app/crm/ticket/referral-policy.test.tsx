import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { TicketCard } from "../api/ticket";

vi.mock("@headlessui/react", async (original) => ({
  ...(await original<object>()),
  DialogTitle: ({ children }: { children: ReactNode }) => <h2>{children}</h2>,
  Popover: ({ children }: { children: (props: { close: () => void }) => ReactNode }) => (
    <div>{children({ close: () => {} })}</div>
  ),
  PopoverButton: ({ children }: { children: ReactNode }) => <button>{children}</button>,
  PopoverPanel: ({ children }: { children: ReactNode }) => <div role="menu">{children}</div>,
}));
vi.mock("@plane/ui", async (original) => ({
  ...(await original<object>()),
  ModalCore: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));
vi.mock("../api/workspace", () => ({ useMembers: () => ({ data: [] }) }));
vi.mock("../api/ticket", () => ({
  useTicketCard: () => ({
    data: {
      progress_percent: 0,
      details: {},
      deadline: { target_minutes: 4500 },
      status: { current: "todo", can_change: true, options: [] },
    },
  }),
  useReferTicket: () => ({ mutate: vi.fn(), isPending: false }),
  useRespondReferral: () => ({ mutate: vi.fn(), isPending: false }),
  useSetTicketTarget: () => ({ mutate: vi.fn(), isPending: false }),
  useChangeTicketStatus: () => ({ mutate: vi.fn(), isPending: false }),
}));
import { ReferDialog, TargetDialog, TargetCard } from "./ticket-panel";
import { TicketRowDialog } from "./row-dialogs";
import { TicketHeader } from "./ticket-header";
import { isTicketTimelineEvent, referralDurationErrors, scheduleDays, scheduleEnd } from "./model";

describe("referral form and concise timeline", () => {
  it("shows the configured workflow destination status without progress input or a competing status selector", () => {
    const card = {
      details: {},
      deadline: {},
      status: {
        current: "todo",
        can_change: false,
        options: [],
        workflow_managed: true,
        referral_routes: [{ code: "handoff", title: "ارجاع", status: "queued", status_title: "در صف انجام" }],
      },
    } as unknown as TicketCard;
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <ReferDialog id="ticket" card={card} mode="refer" onClose={() => {}} />
      </MemoryRouter>
    );
    expect(html).toContain("وضعیت پس از ارجاع");
    expect(html).toContain("در صف انجام");
    expect(html).not.toContain("درصد پیشرفت");
    expect(html).not.toContain("<select");
  });
  it("puts the combined action inside the ticket overflow menu and not among header buttons", () => {
    const card = {
      id: "ticket",
      title: "تیکت",
      details: {},
      read_only: false,
      can: { refer: true, refer_with_deadline: true },
    } as TicketCard;
    const renderHeader = () => renderToStaticMarkup(<TicketHeader card={card} onAction={() => {}} />);
    const html = renderHeader();
    expect(html.match(/انتخاب مهلت و ارجاع/g)).toHaveLength(1);
    expect(html).toMatch(/role="menu"[\s\S]*role="menuitem"[\s\S]*انتخاب مهلت و ارجاع/);
    card.read_only = true;
    expect(renderHeader()).toContain("انتخاب مهلت و ارجاع");
    card.can.refer_with_deadline = false;
    expect(renderHeader()).not.toContain("انتخاب مهلت و ارجاع");
  });
  it("opens the combined row action with the existing budget while keeping plain referral unchanged", () => {
    const renderRowDialog = (kind: "refer" | "refer_with_deadline") =>
      renderToStaticMarkup(
        <MemoryRouter>
          <TicketRowDialog issueId="ticket" kind={kind} onClose={() => {}} />
        </MemoryRouter>
      );
    const combined = renderRowDialog("refer_with_deadline");
    expect(combined).toContain("انتخاب مهلت و ارجاع");
    expect(combined).toMatch(/aria-label="مدت انجام — روز"[^>]*value="3"/);
    expect(combined).toMatch(/aria-label="مدت انجام — ساعت"[^>]*value="3"/);
    expect(renderRowDialog("refer")).not.toContain('aria-label="مدت انجام — روز"');
  });
  it("prefills days and hours only in the combined deadline and referral action", () => {
    const card = {
      progress_percent: 0,
      details: {},
      deadline: { target_minutes: 4500 },
      status: { current: "todo", can_change: true, options: [] },
    } as unknown as TicketCard;
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <ReferDialog id="ticket" card={card} mode="refer" withDeadline onClose={() => {}} />
      </MemoryRouter>
    );
    expect(html).toContain("انتخاب مهلت و ارجاع");
    expect(html).toMatch(/aria-label="مدت انجام — روز"[^>]*value="3"/);
    expect(html).toMatch(/aria-label="مدت انجام — ساعت"[^>]*value="3"/);
  });
  it("shows the day budget, live clock and start/end dates in the deadline card", () => {
    const deadline = {
      state: "running",
      target_minutes: 4320,
      total_minutes: 4320,
      remaining_minutes: 1440,
      started_at: "2026-12-06T08:30:00Z",
      target_at: "2026-12-09T08:30:00Z",
      pending_extension: null,
    } as TicketCard["deadline"];
    const html = renderToStaticMarkup(
      <TargetCard deadline={deadline} readOnly onSetTarget={() => {}} onExtension={() => {}} onDecide={() => {}} />
    );
    expect(html).toContain("مهلت کل");
    expect(html).toContain("تاریخ پایان تیکت");
    expect(html).toContain('dateTime="2026-12-09T08:30:00Z"');
    expect(html).toContain('class="ticket-target-overview"');
    expect(html).toContain('role="progressbar"');
    const waiting = renderToStaticMarkup(
      <TargetCard
        deadline={{ ...deadline, state: "not_started", started_at: null, target_at: null, remaining_minutes: null }}
        readOnly
        onSetTarget={() => {}}
        onExtension={() => {}}
        onDecide={() => {}}
      />
    );
    expect(waiting).toContain("هنوز شروع نشده");
    expect(waiting).not.toContain('aria-label="مهلت باقی‌مانده"');
  });
  it("keeps day counts and end dates aligned across months, years and leap days", () => {
    expect(scheduleDays("2026-12-30", "2027-01-01")).toBe(3);
    expect(scheduleEnd("2026-12-30", "3")).toBe("2027-01-01");
    expect(scheduleDays("2028-02-28", "2028-03-01")).toBe(3);
    expect(scheduleDays("2026-03-20", "2026-03-20")).toBe(1);
    expect(scheduleDays("2026-02-30", "2026-03-04")).toBeNull();
    expect(scheduleDays("2026-03-21", "2026-03-20")).toBeNull();
    expect(scheduleEnd("2026-03-20", "0")).toBe("");
  });
  it("preserves both whole days and hours when editing a budget anchored to the start of work", () => {
    const deadline = { target_minutes: 4500 } as TicketCard["deadline"];
    const html = renderToStaticMarkup(<TargetDialog id="ticket" deadline={deadline} onClose={() => {}} bare />);
    expect(html).not.toContain("از تاریخ");
    expect(html).not.toContain("تا تاریخ — مهلت انجام");
    expect(html).toContain("تعداد روز");
    expect(html).toContain('value="3"');
    expect(html).toContain('aria-label="مدت انجام — روز"');
    expect(html).toContain('aria-label="مدت انجام — ساعت"');
    expect(html).toMatch(/aria-label="مدت انجام — ساعت"[^>]*value="3"/);
    expect(html).not.toContain("دقیقه");
    expect(html).not.toContain("ساعت کاری");
  });
  it("accepts a blank optional duration and rejects malformed entered durations", () => {
    expect(referralDurationErrors("", "")).toEqual([]);
    expect(referralDurationErrors("1", "30")).toEqual([]);
    for (const [hours, minutes] of [
      ["0", "0"],
      ["-1", "30"],
      ["1", "60"],
      ["invalid", ""],
    ]) {
      expect(referralDurationErrors(hours, minutes)).toHaveLength(1);
    }
  });
  it("translates status labels and keeps deadline changes in their dedicated box", () => {
    const card = {
      progress_percent: 0,
      details: {},
      deadline: {},
      status: {
        current: "todo",
        can_change: true,
        options: [
          { id: "todo", title: "Todo", category: "todo" },
          { id: "doing", title: "In Progress", category: "in_progress" },
        ],
      },
    } as TicketCard;
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <ReferDialog id="ticket" card={card} mode="refer" onClose={() => {}} />
      </MemoryRouter>
    );
    expect(html).toContain("باز");
    expect(html).toContain("در حال انجام");
    expect(html).not.toContain(">Todo<");
    expect(html).not.toContain(">In Progress<");
    expect(html).not.toContain("مهلت انجام");
    expect(html).not.toContain("تعداد روز");
    expect(html).not.toContain("دقیقهٔ کاری");
  });
  it.each(["record.created", "ticket.referred", "ticket.routed", "ticket.referral_rejected"])("keeps %s", (type) => {
    expect(isTicketTimelineEvent({ type, kind: "other" })).toBe(true);
  });
  it.each(["record.field_changed", "record.updated", "ticket.target_changed"])("hides form/audit detail %s", (type) => {
    expect(isTicketTimelineEvent({ type, kind: "fields" })).toBe(false);
  });
  it("keeps status changes from the form", () => {
    expect(isTicketTimelineEvent({ type: "record.field_changed", kind: "status" })).toBe(true);
  });
});
