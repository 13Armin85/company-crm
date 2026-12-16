import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { MainTableGrid, readGridPreferences, readLayout } from "./main-table-grid";
import { canonicalSurfaceColumns } from "./column-aliases";
import { dataViewDefinition } from "./view-types";
import type { ViewDefinition } from "./view-types";
import { primaryTablePath } from "./entity-records";
import { columnFilterField, TableColumnFilterContext } from "./table-column-filter";

const remoteFilterContext = {
  cacheKey: "render-budget",
  selected: {},
  onChange: () => {},
  load: async () => ({ options: [], page: 1, more: false }),
};

describe("one primary table", () => {
  it("leaves remote filter options lazy without deriving every page cell on render", () => {
    const text = vi.fn(() => "عنوان");
    const html = renderToStaticMarkup(
      <TableColumnFilterContext.Provider value={remoteFilterContext}>
        <MainTableGrid
          storageKey="lazy-filter-options"
          columns={[{ field: "engine:title", title: "عنوان", width: 180 }]}
          rows={[{ id: "record" }]}
          renderCell={() => "دادهٔ ردیف"}
          cellText={text}
        />
      </TableColumnFilterContext.Provider>
    );
    expect(html).toContain("دادهٔ ردیف");
    expect(html).toContain('aria-label="فیلتر ستون عنوان"');
    expect(text).not.toHaveBeenCalled();
  });
  it("honors visibility choices for date, deadline and creator columns", () => {
    const optional = [
      "native:تاریخ ایجاد تیکت",
      "native:تاریخ پایان تیکت",
      "native:مهلت انجام",
      "native:ایجادکنندهٔ تیکت",
    ];
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => (key === "optional-columns" ? JSON.stringify({ hidden: optional }) : null),
    });
    try {
      const html = renderToStaticMarkup(
        <MainTableGrid
          storageKey="optional-columns"
          columns={["native:عنوان کار", ...optional].map((field) => ({ field, title: field, width: 180 }))}
          rows={[{ id: "record" }]}
          renderCell={() => "داده"}
        />
      );
      for (const field of optional) expect(html).not.toContain(`data-column="${field}"`);
      expect(html).toContain('data-column="native:عنوان کار"');
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("renders readable group labels rather than stored relation identifiers", () => {
    const storedId = "a9803fd2-2f46-40bc-9778-46bb9aa4f642";
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => (key === "group-test" ? JSON.stringify({ group: "recipient" }) : null),
    });
    try {
      const html = renderToStaticMarkup(
        <MainTableGrid
          storageKey="group-test"
          columns={[{ field: "recipient", title: "گیرنده", width: 180 }]}
          rows={[{ id: "record" }]}
          cellText={() => storedId}
          renderCell={() => "داده"}
          renderGroupLabel={() => "کاربر نمونه"}
        />
      );
      expect(html).toContain("کاربر نمونه");
      expect(html).not.toContain(storedId);
      expect(html).toContain('aria-expanded="true"');
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("restores new appearance preferences while accepting older saved layouts", () => {
    expect(readLayout({ columns: [], rowHeight: 48, height: 320 })).toMatchObject({
      fontSize: 13,
      alignment: "start",
      striped: false,
      gridLines: false,
      rowHeight: 48,
      height: 320,
    });
    expect(readLayout({ fontSize: 15, alignment: "center", striped: true, gridLines: true })).toMatchObject({
      fontSize: 15,
      alignment: "center",
      striped: true,
      gridLines: true,
    });
    expect(readLayout({ fontSize: 900, alignment: "unsafe", striped: "true", gridLines: 1 })).toMatchObject({
      fontSize: 13,
      alignment: "start",
      striped: false,
      gridLines: false,
    });
  });
  it("uses server filtering for published form columns and their native aliases", () => {
    expect(columnFilterField("engine:title")).toBe("title");
    expect(columnFilterField("engine:assignee")).toBe("assignee");
    expect(columnFilterField("engine:ticket_state")).toBe("status");
    expect(columnFilterField("engine:project")).toBe("project");
    expect(columnFilterField("native:دسته‌بندی تیکت")).toBe("ticket_type");
    expect(columnFilterField("engine:ticketid")).toBe("engine:ticketid");
  });
  it("restores historical deadline aliases without losing or duplicating the live column", () => {
    expect(
      canonicalSurfaceColumns("ticket", ["native:عنوان کار", "native:موعد", "field:due_date", "native:عملیات"])
    ).toEqual(["native:عنوان کار", "native:مهلت انجام", "native:عملیات"]);
    expect(canonicalSurfaceColumns("project", ["native:موعد"])).toEqual(["native:موعد"]);
  });
  it("keeps resizing, pins and reordering out of the server data query", () => {
    const definition = {
      type: "table",
      version: 1,
      columns: [
        { field: "title", width: 180 },
        { field: "due_date", width: 180 },
      ],
      sort: [],
    } as ViewDefinition;
    const resized = {
      ...definition,
      columns: [
        { field: "due_date", width: 700, pin: "right" as const },
        { field: "title", width: 250 },
      ],
    };
    expect(dataViewDefinition(resized)).toEqual(dataViewDefinition(definition));
    expect(dataViewDefinition({ ...definition, sort: [{ field: "title", direction: "desc" }] })).not.toEqual(
      dataViewDefinition(definition)
    );
  });
  it("clamps malformed stored dimensions", () => {
    expect(
      readGridPreferences({ columns: [{ field: "title", width: -90, pin: "bad" }], height: 90000, rowHeight: 10 })
    ).toEqual({ columns: [{ field: "title", title: "", width: 80, pin: "" }], height: 1000, rowHeight: 64 });
  });
  it("offers resizing on the primary grid while retaining row actions", () => {
    const html = renderToStaticMarkup(
      <MainTableGrid
        storageKey="test"
        columns={[{ field: "title", title: "عنوان", width: 200 }]}
        rows={[{ id: "a" }]}
        renderCell={() => <button aria-label="عملیات کار">⋮</button>}
      />
    );
    expect(html).toContain("تنظیم جدول");
    expect(html).toContain("تغییر ارتفاع جدول");
    expect(html).toContain("فیلتر ستون عنوان");
    expect(html).not.toContain("بدون سنجاق");
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain("aria-controls=");
    expect(html).not.toContain('aria-label="تنظیمات جدول"');
    expect(html).toContain('class=" main-native-table"');
    expect(html).not.toContain('class="schema-data-grid"');
    expect(html).not.toContain("خروجی CSV این صفحه");
    expect(html).toContain("تغییر عرض عنوان");
    expect(html).toContain('aria-label="عملیات کار"');
    expect(html).not.toContain("جدول من");
  });
  it("redirects legacy native table links to their primary page", () => {
    expect(primaryTablePath("ticket", true)).toBe("/issues");
    expect(primaryTablePath("ticket", false)).toBe("/my-work");
    expect(primaryTablePath("customer", false)).toBeNull();
  });
});
