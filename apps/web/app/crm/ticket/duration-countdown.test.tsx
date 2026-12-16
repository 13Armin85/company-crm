import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TicketCountdown, countdownParts, workingClockSeconds } from "./countdown";
import { DurationInput } from "./duration-input";
import { ticketEndAt } from "./model";

describe("ticket day/hour budgets and frozen clock", () => {
  it("advances only within supplied working windows across leave, night and holidays", () => {
    const clock = {
      sampled_at: "2027-01-09T08:00:00Z",
      seconds: 30600,
      direction: -1,
      running: true,
      windows: [
        ["2027-01-09T08:00:00Z", "2027-01-09T09:00:00Z"],
        ["2027-01-09T11:00:00Z", "2027-01-09T12:30:00Z"],
        ["2027-01-11T04:00:00Z", "2027-01-11T12:30:00Z"],
      ] as [string, string][],
      valid_until: "2027-01-16T08:00:00Z",
    };
    expect(workingClockSeconds(clock, Date.parse("2027-01-09T10:00:00Z"))).toBe(27000);
    expect(workingClockSeconds(clock, Date.parse("2027-01-10T12:00:00Z"))).toBe(21600);
    expect(workingClockSeconds({ ...clock, running: false }, Date.parse("2027-01-11T08:00:00Z"))).toBe(30600);
    const html = renderToStaticMarkup(<TicketCountdown clock={clock} active />);
    expect(html).toContain("8:30:00");
  });
  it("calculates the end from the first start plus whole days across month boundaries", () => {
    expect(ticketEndAt({ started_at: "2028-02-28T08:30:00Z", target_minutes: 4320 })).toBe("2028-03-02T08:30:00.000Z");
    expect(ticketEndAt({ started_at: "2026-12-30T08:30:00Z", target_minutes: 4320 })).toBe("2027-01-02T08:30:00.000Z");
    expect(ticketEndAt({ started_at: null, target_at: "2026-12-09T08:30:00Z", target_minutes: 4320 })).toBeNull();
    expect(ticketEndAt({ started_at: "invalid", target_minutes: 4320 })).toBeNull();
    expect(ticketEndAt({ started_at: "2026-12-06T08:30:00Z", target_minutes: null })).toBeNull();
    expect(
      ticketEndAt({ started_at: "2026-12-06T08:30:00Z", target_minutes: 4320, target_at: "2026-12-10T08:30:00Z" })
    ).toBe("2026-12-10T08:30:00Z");
  });
  it("offers whole days and hours without minute inputs", () => {
    const html = renderToStaticMarkup(<DurationInput days="2" hours="3" onDays={() => {}} onHours={() => {}} />);
    expect(html).toContain("مدت انجام — روز");
    expect(html).toContain("مدت انجام — ساعت");
    expect(html).not.toContain("دقیقه");
    expect(html).toContain('max="23"');
  });
  it("keeps completed time fixed and shows overdue time with a minus sign", () => {
    const html = renderToStaticMarkup(
      <TicketCountdown target="2026-12-05T10:00:00Z" stopped="2026-12-05T11:02:03Z" active={false} />
    );
    expect(html).toContain("−0:01:02:03");
    expect(html).toContain("متوقف شده پس از پایان کار");
  });
  it("separates days from hours and supplies a readable tooltip", () => {
    const value = countdownParts(7 * 86400 + 5 * 3600 + 15 * 60 + 37);
    expect(value.text).toBe("7:05:15:37");
    expect(value.description).toBe("۷ روز و ۵ ساعت و ۱۵ دقیقه و ۳۷ ثانیه");
    const html = renderToStaticMarkup(
      <DurationInput daysOnly days="3" hours="0" onDays={() => {}} onHours={() => {}} />
    );
    expect(html).toContain("تعداد روز");
    expect(html).not.toContain("مدت انجام — ساعت");
  });
  it("does not run before work has started", () => {
    expect(renderToStaticMarkup(<TicketCountdown target="2026-12-05T10:00:00Z" active={false} />)).toBe("");
  });
  it("shows a frozen remaining time while a ticket is paused", () => {
    const html = renderToStaticMarkup(
      <TicketCountdown target="2026-12-05T10:00:00Z" stopped="2026-12-05T09:30:17Z" active={false} paused />
    );
    expect(html).toContain("0:00:29:43");
    expect(html).toContain("متوقف تا شروع مجدد کار");
    expect(html).not.toContain("پس از پایان کار");
  });
  it("uses a full-width day field with a separate hint, and retains numeric constraints", () => {
    const html = renderToStaticMarkup(
      <DurationInput daysOnly days="3" hours="0" onDays={() => {}} onHours={() => {}} />
    );
    expect(html).toContain('class="ticket-duration ticket-duration-single"');
    expect(html).toContain("<span>تعداد روز</span>");
    expect(html).toContain('inputMode="numeric" dir="ltr"');
    expect(html).toContain('min="0" max="365" step="1"');
    expect(html).toMatch(/<\/label><p class="ticket-hint">/);
    const hoursOnly = renderToStaticMarkup(
      <DurationInput hideDays days="0" hours="2" onDays={() => {}} onHours={() => {}} />
    );
    expect(hoursOnly).toContain('class="ticket-duration ticket-duration-single"');
    expect(hoursOnly).toContain('max="23"');
  });
});
