import { describe, expect, it } from "vitest";
import { canKeepTablePage } from "./table-query";

describe("table page continuity", () => {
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
});
