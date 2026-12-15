import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { selectTableRows, tableSelectionState } from "./table-selection";
import { MainTableGrid } from "./main-table-grid";
import { BulkTicketToolbar } from "../ticket/bulk-actions";

describe("work table multi selection", () => {
  it("selects and clears a page without duplicates or affecting off-page selections", () => {
    expect(selectTableRows(["outside", "one"], ["one", "two"], true)).toEqual(["outside", "one", "two"]);
    expect(selectTableRows(["outside", "one", "two"], ["one", "two"], false)).toEqual(["outside"]);
  });
  it("keeps select-page within the atomic API limit even on a 100 row page", () => {
    const page = Array.from({ length: 100 }, (_, index) => String(index));
    const selected = selectTableRows([], page, true, 50);
    expect(selected).toHaveLength(50);
    expect(tableSelectionState(selected, page, 50)).toEqual({ checked: true, mixed: false });
    expect(selectTableRows(selected, page, false, 50)).toEqual([]);
    expect(selectTableRows(selected, ["extra"], true, 50)).toEqual(selected);
  });
  it("reflects partial selection and an empty page accurately", () => {
    expect(tableSelectionState(["one"], ["one", "two"], 50)).toEqual({ checked: false, mixed: true });
    expect(tableSelectionState([], [], 50)).toEqual({ checked: false, mixed: false });
  });
  it("renders human selection labels while keeping actions fixed on the opposite edge", () => {
    const html = renderToStaticMarkup(
      <MainTableGrid
        storageKey="bulk-contract"
        columns={[
          { field: "title", title: "عنوان", width: 200 },
          { field: "native:عملیات", title: "عملیات", width: 100 },
        ]}
        rows={[{ id: "record-guid-1" }, { id: "record-guid-2" }]}
        renderCell={() => "کار"}
        selection={{
          ids: ["record-guid-1"],
          onChange: () => {},
          limit: 50,
          label: (id) => (id.endsWith("1") ? "کار اول" : "کار دوم"),
        }}
      />
    );
    expect(html.match(/type="checkbox"/g)).toHaveLength(3);
    expect(html).toContain("main-table-selection");
    expect(html).toContain('aria-checked="mixed"');
    expect(html).toContain('aria-label="انتخاب کار اول"');
    expect(html).not.toContain('aria-label="انتخاب record-guid');
    expect(html).toContain("left:0");
  });
  it.each([0, 2])("keeps group operations discoverable with %s rows selected", (count) => {
    const html = renderToStaticMarkup(
      <BulkTicketToolbar
        count={count}
        busy={false}
        canChangeStatus
        onStatus={() => {}}
        onRefer={() => {}}
        onClear={() => {}}
      />
    );
    expect(html).toContain("تغییر وضعیت گروهی");
    expect(html).toContain("ارجاع گروهی");
    expect((html.match(/disabled=""/g) || []).length).toBe(count ? 0 : 2);
  });
  it("disables all operations while saving and respects the status permission", () => {
    const busy = renderToStaticMarkup(
      <BulkTicketToolbar count={2} busy canChangeStatus onStatus={() => {}} onRefer={() => {}} onClear={() => {}} />
    );
    expect(busy.match(/disabled=""/g)).toHaveLength(3);
    const restricted = renderToStaticMarkup(
      <BulkTicketToolbar
        count={2}
        busy={false}
        canChangeStatus={false}
        onStatus={() => {}}
        onRefer={() => {}}
        onClear={() => {}}
      />
    );
    expect(restricted).not.toContain("تغییر وضعیت گروهی");
  });
});
