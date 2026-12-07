import { describe, expect, it } from "vitest";
import { durationError, durationLabel, durationParts } from "./duration";
import { ticketEndAt } from "./model";

describe("elapsed day/hour deadlines", () => {
  it("preserves days plus hours on edit and calculates their exact end", () => {
    expect(durationParts(4500)).toEqual({ days: 3, hours: 3 });
    expect(durationParts(180)).toEqual({ days: 0, hours: 3 });
    expect(durationParts(null)).toEqual({ days: 0, hours: 0 });
    expect(durationLabel(4500)).toBe("۳ روز و ۳ ساعت");
    expect(durationLabel(180)).toBe("۳ ساعت");
    expect(durationLabel(4320)).toBe("۳ روز");
    expect(ticketEndAt({ started_at: "2026-12-30T23:00:00Z", target_minutes: 4500 })).toBe("2027-01-03T02:00:00.000Z");
  });
  it("accepts an hours-only deadline and optional empty creation budget", () => {
    expect(durationError("0", "3")).toBeUndefined();
    expect(durationError("3", "23")).toBeUndefined();
    expect(durationError("365", "0")).toBeUndefined();
    expect(durationError("0", "0", true)).toBeUndefined();
    expect(durationError("0", "0")).toBeDefined();
  });
  it.each([
    ["-1", "3"],
    ["1", "24"],
    ["1.5", "0"],
    ["1", "1.5"],
    ["365", "1"],
    ["NaN", "3"],
  ])("rejects invalid day/hour values %s / %s", (days, hours) => expect(durationError(days, hours)).toBeDefined());
});
