import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  ISSUE_STATUS_COLUMNS,
  KanbanReference,
  kanbanColumns,
  kanbanGroups,
  matchesKanbanColumn,
  statusFromDropTarget,
} from "./kanban";
import { WORK_STATUS_LABELS, WORK_STATUS_UI } from "./work-statuses";
import type { Issue } from "./types";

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
  it("shows the configured board statuses with merged following done", () => {
    expect(ISSUE_STATUS_COLUMNS.map((column) => column.id)).toEqual([
      "todo",
      "queued",
      "in_progress",
      "done",
      "merged",
      "testing",
      "test_passed",
      "test_failed",
      "review",
      "analysis",
      "initial_review",
      "not_bug",
      "blocked",
      "duplicate",
      "impossible",
      "closed",
    ]);
  });

  it("only accepts workflow columns as status drop targets", () => {
    expect(statusFromDropTarget("queued")).toBe("Todo");
    expect(statusFromDropTarget("merged")).toBe("Done");
    expect(statusFromDropTarget("review")).toBe("Review");
    expect(statusFromDropTarget("issue-id")).toBeUndefined();
    expect(statusFromDropTarget(undefined)).toBeUndefined();
  });

  it("uses the project's actual state IDs as drop targets", () => {
    const columns = kanbanColumns([
      { id: "project-doing", name: "در حال انجام", group: "started", color: "#456", status: "In Progress" },
      { id: "project-review", name: "در دست بررسی", group: "started", color: "#789", status: "Review" },
    ]);
    expect(columns).toEqual([
      {
        id: "state:project-doing",
        stateId: "project-doing",
        code: "in_progress",
        status: "In Progress",
        title: "در حال انجام",
        color: "#456",
        category: "in_progress",
      },
      {
        id: "state:project-review",
        stateId: "project-review",
        code: "review",
        status: "Review",
        title: "در دست بررسی",
        color: "#789",
        category: "in_progress",
      },
    ]);
  });

  it("groups existing status columns under the three ticket categories (ن۶)", () => {
    const groups = kanbanGroups(
      kanbanColumns([
        { id: "a", name: "Backlog", group: "backlog", color: "#1", status: "Todo" },
        { id: "b", name: "در حال انجام", group: "started", color: "#2", status: "In Progress" },
        { id: "c", name: "Done", group: "completed", color: "#3", status: "Done" },
        { id: "d", name: "لغو", group: "cancelled", color: "#4", status: "Done" },
      ])
    );
    expect(groups.map((group) => [group.title, group.columns.map((column) => column.id)])).toEqual([
      ["انجام‌نشده", ["state:a"]],
      ["در حال انجام", ["state:b"]],
      ["انجام‌شده", ["state:c"]],
    ]);
    const plain = kanbanGroups(kanbanColumns());
    expect(plain.find((group) => group.category === "in_progress")?.columns.map((column) => column.id)).toEqual([
      "in_progress",
      "testing",
      "test_failed",
      "review",
      "initial_review",
      "blocked",
    ]);
  });

  it("matches each ticket to its exact status column", () => {
    const columns = kanbanColumns();
    expect(columns.map((column) => column.title)).toEqual(expect.arrayContaining(Object.values(WORK_STATUS_LABELS)));
    for (const [code, label] of Object.entries(WORK_STATUS_LABELS)) {
      const issue = { scope: "workspace", statusCode: code, statusLabel: label, status: WORK_STATUS_UI[code] } as Issue;
      const matches = columns.filter((column) => matchesKanbanColumn(issue, column));
      expect(matches.map((column) => column.code)).toEqual([code]);
      expect(
        columns.filter((column) =>
          matchesKanbanColumn({ ...issue, scope: "project", statusCode: "state-uuid" }, column)
        )
      ).toEqual(matches);
    }
  });
  it("keeps equivalent legacy project states in the same column without including other statuses", () => {
    const [queued] = kanbanColumns([
      { id: "legacy-backlog", name: "Backlog", group: "backlog", color: "#1", status: "Todo" },
      { id: "current-queued", name: "در صف انجام", group: "backlog", color: "#2", status: "Todo" },
    ]);
    expect(matchesKanbanColumn({ stateId: "current-queued", statusLabel: "در صف انجام" } as Issue, queued)).toBe(true);
    expect(matchesKanbanColumn({ stateId: "analysis", statusLabel: "در انتظار تحلیل" } as Issue, queued)).toBe(false);
  });
});
