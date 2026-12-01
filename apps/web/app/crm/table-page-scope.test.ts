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
});
