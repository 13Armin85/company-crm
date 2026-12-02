import { describe, expect, it } from "vitest";
import { MY_WORK_TABS, myWorkTab } from "./my-work-tabs";

describe("simple personal work navigation", () => {
  it("offers five non-overlapping navigation choices without a second preset row", () => {
    expect(MY_WORK_TABS.map((tab) => tab.label)).toEqual(["همه", "من", "ارجاع‌شده توسط من", "عقب‌افتاده", "بسته‌شده"]);
    expect(new Set(MY_WORK_TABS.map((tab) => tab.id)).size).toBe(5);
  });
  it("opens all personal history by default and preserves referral links", () => {
    expect(myWorkTab(null)).toBe("history");
    expect(myWorkTab("referred")).toBe("referred");
    expect(myWorkTab("all")).toBe("history");
    expect(myWorkTab("today")).toBe("overdue");
    expect(myWorkTab("upcoming")).toBe("mine");
    expect(myWorkTab("invalid")).toBe("history");
  });
});
