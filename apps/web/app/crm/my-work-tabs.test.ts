import { describe, expect, it } from "vitest";
import { MY_WORK_TABS, myWorkTab } from "./my-work-tabs";

describe("simple personal work navigation", () => {
  it("puts in-progress work first without losing existing work filters", () => {
    expect(MY_WORK_TABS.map((tab) => tab.label)).toEqual([
      "در حال انجام",
      "همه",
      "من",
      "ارجاع‌شده توسط من",
      "عقب‌افتاده",
      "بسته‌شده",
    ]);
    expect(new Set(MY_WORK_TABS.map((tab) => tab.id)).size).toBe(6);
  });
  it("opens all personal history by default and preserves referral links", () => {
    expect(myWorkTab(null)).toBe("in_progress");
    expect(myWorkTab("referred")).toBe("referred");
    expect(myWorkTab("all")).toBe("history");
    expect(myWorkTab("today")).toBe("overdue");
    expect(myWorkTab("upcoming")).toBe("mine");
    expect(myWorkTab("invalid")).toBe("in_progress");
  });
});
