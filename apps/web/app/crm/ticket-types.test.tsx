import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { EntityDefinition } from "./engine/api";
import { emptyIssueFilters } from "./filter-rules";
import { taskTableParams } from "./table-hooks";
import {
  selectedTicketTypes,
  ticketTypeFilterParams,
  ticketTypeOptions,
  ticketTypeQueryValue,
  toggleTicketType,
} from "./ticket-types";
import { WorkTypeFilters } from "./work-type-filters";

const options = [
  { code: "phone", title: "تماس تلفنی" },
  { code: "custom", title: "نوع سفارشی" },
];

describe("configured ticket type filters", () => {
  it("shares the creation form's active children and configured ordering, without mutating the catalog", () => {
    const entities = [
      { id: "root", code: "ticket", parent: null },
      { id: "custom", code: "custom", title: "سفارشی", parent: "root", is_active: true, ticket_type_order: 2 },
      { id: "phone", code: "phone", title: "تماس", parent: "root", is_active: true, ticket_type_order: 1 },
      { id: "inactive", code: "inactive", parent: "root", is_active: false },
      { id: "other", code: "other", parent: null, is_active: true },
    ] as EntityDefinition[];
    expect(ticketTypeOptions(entities).map((item) => item.code)).toEqual(["phone", "custom"]);
    expect(entities[1].code).toBe("custom");
    expect(ticketTypeOptions(entities.slice(1))).toEqual([]);
  });
  it("round trips all, none and multiple selections while preserving unrelated URL context", () => {
    const params = new URLSearchParams("work_group=tickets&tab=closed&view=chart");
    for (const selected of [null, [], ["phone", "custom"]]) {
      const next = ticketTypeFilterParams(params, selected);
      expect(selectedTicketTypes(next)).toEqual(selected);
      expect(next.has("work_group")).toBe(false);
      expect(next.get("tab")).toBe("closed");
      expect(next.get("view")).toBe("chart");
    }
    expect(params.get("work_group")).toBe("tickets");
  });
  it("can remove, add, clear and restore all types without an ambiguous empty filter", () => {
    expect(toggleTicketType(null, "phone", options)).toEqual(["custom"]);
    expect(toggleTicketType(["phone"], "phone", options)).toEqual([]);
    expect(toggleTicketType([], "phone", options)).toEqual(["phone"]);
    expect(toggleTicketType(["phone"], "custom", options)).toBeNull();
    expect(ticketTypeQueryValue(null)).toBeUndefined();
    expect(ticketTypeQueryValue([])).toBe("__none__");
    expect(selectedTicketTypes(new URLSearchParams("ticket_types=phone,phone,custom"))).toEqual(["phone", "custom"]);
  });
  it("carries none and multi-select to the same request parameters used by paging and CSV", () => {
    for (const view of ["all", "mine"] as const) {
      const common = { view, tab: "all", q: "", filters: emptyIssueFilters(), today: "2026-12-22" };
      expect(taskTableParams({ ...common, ticketTypes: [] }).ticket_types).toBe("__none__");
      expect(taskTableParams({ ...common, ticketTypes: ["phone", "custom"] }).ticket_types).toEqual([
        "phone",
        "custom",
      ]);
      expect(taskTableParams(common).ticket_types).toBeUndefined();
    }
  });
  it("renders native accessible checkboxes for every configured type, with reliable loading and retry states", () => {
    const render = (selected: string[] | null, extra = {}) =>
      renderToStaticMarkup(<WorkTypeFilters options={options} selected={selected} onChange={vi.fn()} {...extra} />);
    expect(render(null).match(/checked=""/g)).toHaveLength(options.length);
    expect(render(null)).not.toContain("همه انواع");
    expect(render(["phone"]).match(/checked=""/g)).toHaveLength(1);
    expect(render([])).not.toContain('checked=""');
    expect(render(null)).toContain("نوع سفارشی");
    expect(render(null, { loading: true })).toContain('aria-busy="true"');
    expect(render(null, { error: true })).toContain("تلاش دوباره");
  });
});
