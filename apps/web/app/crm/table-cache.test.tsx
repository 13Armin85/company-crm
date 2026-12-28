import { describe, expect, it } from "vitest";
import { reconcileCachedWork, rollbackCachedWork, tableAccessScope, updateCachedWork } from "./table-cache";
import { canKeepTablePage } from "./table-query";
import { gridPinOffsets, gridSlots } from "@plane/ui";
import { DataGrid } from "@plane/ui";
import { createRef } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { Issue } from "./types";

const issueRow = (id: string) => ({ id, status: "Todo" }) as Issue;
describe("table envelopes and access-scoped cache", () => {
  it("updates only the selected mapped row and retains native results and pagination", () => {
    const first = issueRow("first"),
      second = issueRow("second"),
      results = [{ id: "native" }];
    const page = { rows: [first, second], results, count: 100, page: 2 };
    const next = updateCachedWork(page, "first", (r) => ({ ...r, status: "Done" })) as typeof page;
    expect(next.rows[0].status).toBe("Done");
    expect(next.rows[1]).toBe(second);
    expect(next.results).toBe(results);
    expect(next.count).toBe(100);
    expect(updateCachedWork(page, "missing", (r) => r)).toBe(page);
    expect(updateCachedWork([first, second], "first", (r) => ({ ...r, status: "Done" }))).toMatchObject([
      { status: "Done" },
      { status: "Todo" },
    ]);
  });
  it("does not undo a successful concurrent edit on another row", () => {
    const before = { rows: [issueRow("first"), issueRow("second")] };
    const optimistic = updateCachedWork(before, "first", (r) => ({ ...r, status: "Done" }));
    const concurrent = updateCachedWork(optimistic, "second", (r) => ({ ...r, status: "Review" }));
    expect(rollbackCachedWork(concurrent, before, optimistic, "first")).toMatchObject({
      rows: [{ status: "Todo" }, { status: "Review" }],
    });
    const newer = updateCachedWork(optimistic, "first", (r) => ({ ...r, status: "Blocked" }));
    expect(rollbackCachedWork(newer, before, optimistic, "first")).toBe(newer);
  });
  it("separates users and permission scopes and never reuses a different filter as a placeholder", () => {
    const scope = tableAccessScope("one", { permissions: ["View", "Edit"] });
    expect(scope).toBe(tableAccessScope("one", { permissions: ["Edit", "View"] }));
    expect(scope).not.toBe(tableAccessScope("two", { permissions: ["Edit", "View"] }));
    expect(scope).not.toBe(tableAccessScope("one", { permissions: ["View"] }));
    const key = ["issues", "workspace", "page", { view: "mine", q: "first" }, 1, 25, scope];
    expect(
      canKeepTablePage(key, "issues", "workspace", "mine", undefined, undefined, undefined, scope, {
        view: "mine",
        q: "first",
      })
    ).toBe(true);
    expect(
      canKeepTablePage(key, "issues", "workspace", "mine", undefined, undefined, undefined, scope, {
        view: "mine",
        q: "second",
      })
    ).toBe(false);
    expect(canKeepTablePage(key, "issues", "workspace", "mine", undefined, undefined, undefined, "other")).toBe(false);
  });
  it("rolls back only its fields when another mutation changes the same ticket", () => {
    const before = [issueRow("first")];
    const optimistic = updateCachedWork(before, "first", (row) => ({ ...row, status: "Done" }));
    const concurrent = updateCachedWork(optimistic, "first", (row) => ({ ...row, priority: "High" }));
    expect(rollbackCachedWork(concurrent, before, optimistic, "first")).toMatchObject([
      { status: "Todo", priority: "High" },
    ]);
  });
  it("rejects an older server response and accepts the final newer record", () => {
    const latest = [{ ...issueRow("first"), revision: 5, status: "Done" as const }];
    expect(reconcileCachedWork(latest, { ...issueRow("first"), revision: 4 })).toBe(latest);
    expect(reconcileCachedWork(latest, { ...issueRow("first"), revision: 6, status: "Review" })).toMatchObject([
      { revision: 6, status: "Review" },
    ]);
  });
  it("restores the original value when two overlapping edits to the same field both fail", () => {
    const before = [issueRow("first")];
    const first = updateCachedWork(before, "first", (row) => ({ ...row, status: "Done" }));
    const second = updateCachedWork(first, "first", (row) => ({ ...row, status: "Review" }));
    const secondFailed = rollbackCachedWork(second, first, second, "first");
    expect(rollbackCachedWork(secondFailed, before, first, "first")).toMatchObject([{ status: "Todo" }]);
  });
});
describe("horizontal virtual tracks", () => {
  it("honors controlled TanStack order, visibility, sizes and opt-in client sorting", () => {
    const records = [
      { id: "one", value: 1 },
      { id: "two", value: 2 },
    ];
    const html = renderToStaticMarkup(
      <DataGrid
        scrollRef={createRef<HTMLDivElement>()}
        rows={records}
        columns={[
          { id: "value", width: 120, accessor: (row) => row.value },
          { id: "id", width: 160, accessor: (row) => row.id },
        ]}
        getRowId={(row) => row.id}
        tableState={{
          sorting: [{ id: "value", desc: true }],
          columnVisibility: { id: false },
          columnSizing: { value: 240 },
        }}
        tableOptions={{ manualSorting: false }}
        renderHeader={(slots) => (
          <tr>
            {slots.map((slot) => (
              <th key={slot.index} style={{ width: slot.width }}>
                {slot.index}
              </th>
            ))}
          </tr>
        )}
        renderRow={(row) => (
          <tr data-entry-key={row.id}>
            <td>{row.value}</td>
          </tr>
        )}
      />
    );
    expect(html.indexOf('data-entry-key="two"')).toBeLessThan(html.indexOf('data-entry-key="one"'));
    expect(html).toContain("width:240px");
    expect(html).not.toContain("width:160px");
    expect(records[0].id).toBe("one");
  });
  const columns = Array.from({ length: 20 }, (_, i) => ({
    id: String(i),
    width: 100,
    pin: i === 0 ? ("right" as const) : i === 19 ? ("left" as const) : ("" as const),
  }));
  it("keeps disjoint pin tracks aligned with all omitted widths", () => {
    const slots = gridSlots(columns, [0, 8, 9, 10, 19]);
    expect(slots.reduce((sum, slot) => sum + slot.width, 0)).toBe(2000);
    expect(slots.filter((slot) => !slot.gap).map((slot) => slot.index)).toEqual([0, 8, 9, 10, 19]);
    expect(gridPinOffsets(columns).get("0")).toBe(0);
    expect(gridPinOffsets(columns).get("19")).toBe(0);
  });
});
