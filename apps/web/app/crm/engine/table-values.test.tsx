import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { SchemaField } from "@plane/ui";
import { identifierBatches, mergeSurfaceData, surfaceValueText } from "./table-values";
import { SurfaceFieldValue } from "./surface-field-value";

const field = (kind: SchemaField["kind"]) =>
  ({ code: "sample", kind, title: "نمونه", config: {}, binding: { field: "sample" }, is_active: true }) as SchemaField;

describe("complete table values", () => {
  it("merges horizontal column batches without replacing earlier cells of a row", () => {
    expect(
      mergeSurfaceData([{ values: { row: { first: "one" } } }, { values: { row: { last: "two" } } }]).values.row
    ).toEqual({ first: "one", last: "two" });
  });
  it("preserves every page row and selected label across transport batches", () => {
    const identifiers = Array.from({ length: 235 }, (_, index) => String(index));
    const batches = identifierBatches([...identifiers, "0", "10"]);
    expect(batches.map((batch) => batch.length)).toEqual([100, 100, 35]);
    expect(batches.flat()).toEqual(identifiers);
    const result = mergeSurfaceData(
      batches.map((batch) => ({
        values: Object.fromEntries(batch.map((id) => [id, { sample: id }])),
        labels: { sample: Object.fromEntries(batch.map((id) => [id, { title: `نام ${id}` }])) },
      }))
    );
    expect(Object.keys(result.values)).toHaveLength(235);
    expect(Object.keys(result.labels!.sample)).toHaveLength(235);
    expect(result.labels!.sample["234"].title).toBe("نام 234");
  });
  it("does not drop zero, false, long text, multiple selections or formatted date ranges", () => {
    expect(surfaceValueText(field("integer"), 0)).toBe("0");
    expect(surfaceValueText(field("boolean"), false)).toBe("خیر");
    expect(
      surfaceValueText(field("user"), ["one", "two"], { one: { title: "نفر اول" }, two: { title: "نفر دوم" } })
    ).toBe("نفر اول، نفر دوم");
    const long = "متن کامل ".repeat(150).trim();
    expect(surfaceValueText(field("rich_text"), `<p>${long}</p>`)).toBe(long);
    const range = surfaceValueText(field("date_range"), { start: "2026-12-01", end: "2026-12-14" });
    expect(range).toContain(" تا ");
    expect(range).not.toContain("[object Object]");
  });
  it.each(["user", "multi_select", "relation"] as const)("keeps every %s name in the rendered table value", (kind) => {
    const client = new QueryClient();
    const ids = Array.from({ length: 135 }, (_, index) => `choice-${index}`);
    const html = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <SurfaceFieldValue
          code="ticket"
          recordId="work"
          field={field(kind)}
          value={ids}
          labels={Object.fromEntries(ids.map((id, index) => [id, { title: `عنوان ${index}` }]))}
        />
      </QueryClientProvider>
    );
    for (let index = 0; index < 135; index++) expect(html).toContain(`عنوان ${index}`);
    expect(html).not.toContain("choice-134");
  });
});
