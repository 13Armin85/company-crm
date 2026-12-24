import { describe, expect, it } from "vitest";
import { canKeepTablePage } from "./table-query";

describe("table page continuity", () => {
  it("clears old rows when ticket type selection changes", () => {
    const typed = ["issues", "workspace-a", "page", { view: "mine", ticket_types: "phone,bug" }, 2, 25];
    expect(canKeepTablePage(typed, "issues", "workspace-a", "mine", undefined, undefined, "phone,bug")).toBe(true);
    expect(canKeepTablePage(typed, "issues", "workspace-a", "mine", undefined, undefined, "phone")).toBe(false);
    expect(canKeepTablePage(typed, "issues", "workspace-a", "mine")).toBe(false);
  });
  const key = ["issues", "workspace-a", "page", { view: "mine", q: "old" }, 1, 25];

  it("keeps the existing page while searching or paging within the same scope", () => {
    expect(canKeepTablePage(key, "issues", "workspace-a", "mine")).toBe(true);
  });

  it("clears cached rows when switching workspace, table, or visibility scope", () => {
    expect(canKeepTablePage(key, "issues", "workspace-b", "mine")).toBe(false);
    expect(canKeepTablePage(key, "projects", "workspace-a", "mine")).toBe(false);
    expect(canKeepTablePage(key, "issues", "workspace-a", "all")).toBe(false);
    expect(canKeepTablePage(undefined, "issues", "workspace-a", "mine")).toBe(false);
  });
  it("never shows ticket rows while the administrative category is loading", () => {
    const categoryKey = ["issues", "workspace-a", "page", { view: "mine", work_group: "tickets" }, 2, 25];
    expect(canKeepTablePage(categoryKey, "issues", "workspace-a", "mine", "tickets")).toBe(true);
    expect(canKeepTablePage(categoryKey, "issues", "workspace-a", "mine", "administrative")).toBe(false);
  });
  it("discards previous rows when the selected project changes", () => {
    const projectKey = ["issues", "workspace-a", "page", { view: "all", project_ids: "project-a" }, 2, 25];
    expect(canKeepTablePage(projectKey, "issues", "workspace-a", "all", undefined, "project-a")).toBe(true);
    expect(canKeepTablePage(projectKey, "issues", "workspace-a", "all", undefined, "project-b")).toBe(false);
    expect(canKeepTablePage(projectKey, "issues", "workspace-a", "all")).toBe(false);
  });
});
