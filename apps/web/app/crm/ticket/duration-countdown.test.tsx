import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TicketCountdown, countdownParts } from "./countdown";
import { DurationInput } from "./duration-input";

describe("ticket day/hour budgets and frozen clock", () => {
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
});
