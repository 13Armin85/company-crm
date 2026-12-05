import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { TicketCard } from "../api/ticket";

vi.mock("@headlessui/react", async (original) => ({
  ...(await original<object>()),
  DialogTitle: ({ children }: { children: ReactNode }) => <h2>{children}</h2>,
}));
vi.mock("@plane/ui", async (original) => ({
  ...(await original<object>()),
  ModalCore: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));
vi.mock("../api/workspace", () => ({ useMembers: () => ({ data: [] }) }));
vi.mock("../api/ticket", () => ({
  useReferTicket: () => ({ mutate: vi.fn(), isPending: false }),
  useRespondReferral: () => ({ mutate: vi.fn(), isPending: false }),
  useSetTicketTarget: () => ({ mutate: vi.fn(), isPending: false }),
}));
import { ReferDialog, TargetDialog } from "./ticket-panel";
import { isTicketTimelineEvent, referralDurationErrors, scheduleDays, scheduleEnd } from "./model";

describe("referral form and concise timeline", () => {
  it("keeps day counts and end dates aligned across months, years and leap days", () => {
    expect(scheduleDays("2026-12-30", "2027-01-01")).toBe(3);
    expect(scheduleEnd("2026-12-30", "3")).toBe("2027-01-01");
    expect(scheduleDays("2028-02-28", "2028-03-01")).toBe(3);
    expect(scheduleDays("2026-03-20", "2026-03-20")).toBe(1);
    expect(scheduleDays("2026-02-30", "2026-03-04")).toBeNull();
    expect(scheduleDays("2026-03-21", "2026-03-20")).toBeNull();
    expect(scheduleEnd("2026-03-20", "0")).toBe("");
  });
  it("offers Persian date-range controls and day count instead of minute inputs", () => {
    const deadline = { start_date: "2026-12-10", due_date: "2026-12-12", duration_days: 3 } as TicketCard["deadline"];
    const html = renderToStaticMarkup(<TargetDialog id="ticket" deadline={deadline} onClose={() => {}} bare />);
    expect(html).toContain("از تاریخ");
    expect(html).toContain("تا تاریخ — مهلت انجام");
    expect(html).toContain("تعداد روز");
    expect(html).toContain('value="3"');
    expect(html).toMatch(/aria-label="مدت انجام — روز"[^>]*value="3"/);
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
