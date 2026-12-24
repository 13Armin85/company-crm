import { describe, expect, it } from "vitest";
import { workExportParams } from "./work-table-export";
import { taskTableParams } from "../table-hooks";
import { emptyIssueFilters } from "../filter-rules";
import type { GridExportOptions } from "./main-table-grid";

const options: GridExportOptions = {
  columns: [
    { field: "native:وضعیت", title: "وضعیت" },
    { field: "native:عنوان کار", title: "موضوع تیکت" },
    { field: "native:عملیات", title: "عملیات" },
  ],
  rowIds: ["row-on-page-two"],
  filters: {},
  sort: "native:عنوان کار",
  direction: "desc",
  group: "native:وضعیت",
};

describe("complete work table CSV", () => {
  it("retains the exact server filters and search while excluding pagination", () => {
    const table = taskTableParams({
      view: "mine",
      ticketTypes: ["ticket-phone", "ticket-administrative"],
      tab: "in_progress",
      q: "متن جستجو",
      today: "2026-12-07",
      unifiedTabs: true,
      columnFilters: { priority: ["high"] },
      filters: { ...emptyIssueFilters(), projectIds: ["project-one"] },
    });
    const request = workExportParams({ ...table, page: 2, page_size: 10 }, options);
    expect(request).toMatchObject({
      view: "mine",
      tab: "in_progress",
      q: "متن جستجو",
      tabs: "unified",
      project_ids: "project-one",
      ticket_types: "ticket-phone,ticket-administrative",
      column_filters: JSON.stringify({ priority: ["high"] }),
      export: "csv",
      include_counts: "false",
    });
    expect(request).not.toHaveProperty("page");
    expect(request).not.toHaveProperty("page_size");
    expect(request).not.toHaveProperty("export_row_ids");
  });
  it("exports visible headers in their exact order and preserves sorting", () => {
    const request = workExportParams({}, options);
    expect(JSON.parse(request.export_columns)).toEqual(options.columns.slice(0, 2));
    expect(JSON.parse(request.export_sort)).toEqual([
      { field: "native:وضعیت", direction: "asc" },
      { field: "native:عنوان کار", direction: "desc" },
    ]);
  });
  it("uses locally filtered project row IDs only when a local filter actually narrows the rows", () => {
    expect(workExportParams({}, options, true)).not.toHaveProperty("export_row_ids");
    const filtered = { ...options, filters: { "native:وضعیت": ["باز"] } };
    expect(JSON.parse(workExportParams({}, filtered, true).export_row_ids)).toEqual(options.rowIds);
    expect(workExportParams({}, filtered, false)).not.toHaveProperty("export_row_ids");
  });
});
