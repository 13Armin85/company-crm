import { describe, expect, it } from "vitest";
import { issueStatusFromState, stateNameFa, statusDisplayFa } from "./issue-status";

describe("Persian state labels", () => {
  it("uses a Persian semantic label for an untranslated custom state in work lists", () => {
    expect(statusDisplayFa("Custom state", "In Progress")).toBe("در حال انجام");
    expect(statusDisplayFa("بازبینی مدیر", "Review")).toBe("بازبینی مدیر");
  });
  it.each([
    ["Backlog", "در صف انجام"],
    [" backlog ", "در صف انجام"],
    ["Cancelled", "غیر قابل انجام"],
    ["Canceled", "غیر قابل انجام"],
    ["cancceled", "غیر قابل انجام"],
    ["Todo", "باز"],
    ["In Progress", "در حال انجام"],
    ["in_progress", "در حال انجام"],
    ["to_do", "باز"],
    ["unstarted", "باز"],
    ["started", "در حال انجام"],
    ["Review", "در دست بررسی"],
    ["Done", "انجام شده"],
    ["Blocked", "منتظر جواب"],
    ["Custom state", "Custom state"],
  ])("shows %s as %s without changing its stored state", (name, expected) => {
    expect(stateNameFa(name)).toBe(expected);
  });
});

describe("issue workflow status mapping", () => {
  it.each([
    ["unstarted", "برای انجام", "Todo"],
    ["backlog", "کار جدید", "Todo"],
    ["started", "در حال انجام", "In Progress"],
    ["started", "بازبینی", "Review"],
    ["completed", "انجام‌شده", "Done"],
    ["cancelled", "مسدود", "Done"],
    [" UNSTARTED ", "شروع نشده", "Todo"],
    ["completed", "Custom active label", "Done"],
    [undefined, "Unstarted", "Todo"],
    [undefined, "انجام‌نشده", "Todo"],
    [undefined, "انجام‌شده", "Done"],
    [undefined, "In Progress", "In Progress"],
    [undefined, "Review", "Review"],
    [undefined, "Blocked", "Blocked"],
    [undefined, "cancceled", "Blocked"],
    [undefined, undefined, "Todo"],
  ])("maps group %s and label %s to %s", (group, name, expected) => {
    expect(issueStatusFromState(group, name)).toBe(expected);
  });
});
