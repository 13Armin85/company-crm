import { describe, expect, it } from "vitest";
import { issueStatusFromState, projectStateForStatus, stateNameFa, statusDisplayFa } from "./issue-status";
import type { ProjectState } from "./types";

describe("exact workflow destinations", () => {
  const states: ProjectState[] = [
    { id: "test", semanticCode: "testing", name: "در حال تست", status: "In Progress", group: "started", color: "#1" },
    {
      id: "doing",
      semanticCode: "in_progress",
      name: "در حال انجام",
      status: "In Progress",
      group: "started",
      color: "#2",
    },
    { id: "open", semanticCode: "todo", name: "باز", status: "Todo", group: "unstarted", color: "#3" },
    { id: "queue", semanticCode: "queued", name: "در صف انجام", status: "Todo", group: "backlog", color: "#4" },
    { id: "closed", semanticCode: "closed", name: "بسته", status: "Done", group: "completed", color: "#5" },
    { id: "finished", semanticCode: "done", name: "انجام‌شده", status: "Done", group: "completed", color: "#6" },
  ];
  it("keeps queued distinct from open and never substitutes another state in the same UI group", () => {
    expect(projectStateForStatus(states, "Todo", "queued")?.id).toBe("queue");
    expect(projectStateForStatus(states, "Todo", "todo")?.id).toBe("open");
    expect(projectStateForStatus(states, "In Progress", "in_progress")?.id).toBe("doing");
    expect(projectStateForStatus(states, "Done", "done")?.id).toBe("finished");
  });
  it("preserves every existing menu destination and rejects unknown native IDs", () => {
    expect(projectStateForStatus(states, "In Progress", "testing")?.id).toBe("test");
    expect(projectStateForStatus(states, "Done", "closed")?.id).toBe("closed");
    expect(projectStateForStatus(states, "In Progress", "test")?.id).toBe("test");
    expect(projectStateForStatus(states, "In Progress", "foreign-project-state")).toBeUndefined();
  });
});

describe("Persian state labels", () => {
  it("preserves a custom label instead of inventing a different status", () => {
    expect(statusDisplayFa("Custom state", "In Progress")).toBe("Custom state");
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
