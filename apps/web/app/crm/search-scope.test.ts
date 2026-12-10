import { describe, expect, it } from "vitest";
import { canKeepSearchResults } from "./table-query";

describe("search result continuity", () => {
  it("retains the current source while a new phrase is being fetched", () => {
    expect(canKeepSearchResults(["dashboard-team", "company", { search: "رضا" }], "dashboard-team", "company")).toBe(
      true
    );
  });
  it("clears old results on workspace or data source changes", () => {
    expect(canKeepSearchResults(["dashboard-team", "other"], "dashboard-team", "company")).toBe(false);
    expect(canKeepSearchResults(["daily-options", "company"], "dashboard-team", "company")).toBe(false);
    expect(canKeepSearchResults(undefined, "dashboard-team", "company")).toBe(false);
    expect(canKeepSearchResults(["dashboard-team", undefined], "dashboard-team", undefined)).toBe(false);
  });
});
