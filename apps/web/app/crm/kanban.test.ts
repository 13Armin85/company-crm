import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ISSUE_STATUS_COLUMNS, KanbanReference, kanbanColumns, kanbanGroups, statusFromDropTarget } from "./kanban";

describe("kanban ticket numbers", () => {
  const base = { projectIdentifier: "PRJ000007", sequenceId: 12 };
  const render = (workNumber?: string) =>
    renderToStaticMarkup(createElement(KanbanReference, { issue: { ...base, workNumber } }));
  it("shows the saved ticket number including its leading zeroes", () => {
    const html = render("TKT-000123");
    expect(html).toContain('title="شماره تیکت"');
    expect(html).toContain('dir="ltr"');
    expect(html).toContain(">TKT-000123</span>");
    expect(html).not.toContain("PRJ000007");
  });
  it.each([undefined, "", "   "])("keeps the existing identifier when the number is absent: %s", (number) => {
    expect(render(number)).toContain('title="شناسه کار">PRJ000007-۱۲</span>');
  });
  it("switches back to the existing identifier after the ticket number is cleared", () => {
    expect(render("تیکت-۱۲۳")).toContain("تیکت-۱۲۳");
    expect(render("")).toContain("PRJ000007-۱۲");
    expect(
      renderToStaticMarkup(createElement(KanbanReference, { issue: { projectIdentifier: "TEAM", sequenceId: 9 } }))
    ).toContain("TEAM-۹");
  });
});

describe("CRM kanban statuses", () => {
  it("provides every supported workflow status as a drop target", () => {
    expect(ISSUE_STATUS_COLUMNS.map((column) => column.id)).toEqual([
      "Todo",
      "In Progress",
      "Review",
      "Done",
      "Blocked",
    ]);
  });

  it("only accepts workflow columns as status drop targets", () => {
    expect(statusFromDropTarget("Review")).toBe("Review");
    expect(statusFromDropTarget("issue-id")).toBeUndefined();
    expect(statusFromDropTarget(undefined)).toBeUndefined();
  });

  it("uses the project's actual state IDs as drop targets", () => {
    const columns = kanbanColumns([
      { id: "project-review", name: "منتظر بررسی", group: "started", color: "#456", status: "Review" },
    ]);
    expect(columns).toEqual([
      {
        id: "state:project-review",
        stateId: "project-review",
        status: "Review",
        title: "منتظر بررسی",
        color: "#456",
        category: "in_progress",
      },
    ]);
  });

  it("groups existing status columns under the three ticket categories (ن۶)", () => {
    const groups = kanbanGroups(
      kanbanColumns([
        { id: "a", name: "Backlog", group: "backlog", color: "#1", status: "Todo" },
        { id: "b", name: "Doing", group: "started", color: "#2", status: "In Progress" },
        { id: "c", name: "Done", group: "completed", color: "#3", status: "Done" },
        { id: "d", name: "لغو", group: "cancelled", color: "#4", status: "Done" },
      ])
    );
    expect(groups.map((group) => [group.title, group.columns.map((column) => column.id)])).toEqual([
      ["انجام‌نشده", ["state:a"]],
      ["در حال انجام", ["state:b"]],
      ["انجام‌شده", ["state:c", "state:d"]],
    ]);
    const plain = kanbanGroups(kanbanColumns());
    expect(plain.find((group) => group.category === "in_progress")?.columns.map((column) => column.id)).toEqual([
      "In Progress",
      "Review",
      "Blocked",
    ]);
  });
});
