import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { ExtensionNotification, OverdueTicketInfo } from "./deadline-actions";

const review = vi.hoisted(() => ({ status: "approved", statusTitle: "تأییدشده" }));
vi.mock("../access/components", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  AccessModal: ({ title, children }: { title: string; children: ReactNode }) => (
    <section>
      <h2>{title}</h2>
      {children}
    </section>
  ),
}));
vi.mock("../api/ticket", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useDecideTicketExtension: () => ({ isPending: false }),
  useTicketExtensionReview: () => ({
    data: {
      title: "تیکت آزمایشی",
      number: "TKT-001",
      can_decide: false,
      extension: {
        status: review.status,
        status_title: review.statusTitle,
        previous_target_text: "مهلت قبلی",
        requested_target_text: "موعد تمدید",
        decision_reason: "توضیح ثبت‌شدهٔ بررسی‌کننده",
        decided_by: "بررسی‌کننده",
        decided_at: "2026-12-28T07:30:00Z",
      },
    },
  }),
}));

describe("extension result in the notification dialog", () => {
  it.each([
    ["approved", "تأییدشده"],
    ["rejected", "ردشده"],
  ])("shows %s with the recorded decision and without decision buttons", (status, statusTitle) => {
    review.status = status;
    review.statusTitle = statusTitle;
    const html = renderToStaticMarkup(<ExtensionNotification id="ticket" extensionId="extension" onClose={() => {}} />);
    expect(html).toContain("نتیجهٔ درخواست تمدید تیکت");
    expect(html).toContain(statusTitle);
    expect(html).toContain("توضیح ثبت‌شدهٔ بررسی‌کننده");
    expect(html).not.toContain("تأیید و افزایش مهلت");
    expect(html).not.toContain("رد درخواست");
  });
});

describe("overdue ticket information", () => {
  it("shows the human ticket number and subject instead of an internal identifier", () => {
    const ticket = {
      id: "82c90ccc-26ff-45c8-a6e4-3d94b7f04d1d",
      number: "TT12345",
      title: "بررسی تأخیر تیکت",
    };
    const html = renderToStaticMarkup(<OverdueTicketInfo ticket={ticket} />);
    expect(html).toContain("شماره تیکت");
    expect(html).toContain("TT12345");
    expect(html).toContain("موضوع تیکت");
    expect(html).toContain(ticket.title);
    expect(html).not.toContain(ticket.id);
  });
});
