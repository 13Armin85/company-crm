import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { dashboardNotes, NoteWidget } from "./notes";

describe("personal dashboard notes", () => {
  it("preserves legacy text without reviving an intentionally deleted note", () => {
    expect(dashboardNotes({ text: "یادداشت قبلی" })).toEqual([{ id: "legacy-note", text: "یادداشت قبلی" }]);
    expect(dashboardNotes({ text: "یادداشت قبلی", notes: [] })).toEqual([]);
    expect(dashboardNotes({ text: "  " })).toEqual([]);
  });
  it("shows stored notes and individual edit/delete controls", () => {
    const notes = [
      { id: "first", text: "یادداشت من" },
      { id: "second", text: "یادداشت بعدی" },
    ];
    const html = renderToStaticMarkup(<NoteWidget notes={notes} onSave={async () => {}} />);
    expect(html).toContain("یادداشت‌های ذخیره‌شده");
    expect(html).toContain("یادداشت من");
    expect(html).toContain("یادداشت بعدی");
    expect(html.match(/aria-label="ویرایش یادداشت"/g)).toHaveLength(2);
    expect(html.match(/aria-label="حذف یادداشت"/g)).toHaveLength(2);
    expect(html).not.toContain("textarea");
    expect(html).toContain("یادداشت جدید");
  });
  it("offers an empty editor with a dedicated compact save button", () => {
    const html = renderToStaticMarkup(<NoteWidget notes={[]} onSave={async () => {}} />);
    expect(html).toContain("یادداشت شخصی");
    expect(html).toContain('class="dashboard-note-save" disabled=""');
    expect(html).toContain("ذخیره یادداشت");
  });
  it("renders shared notes read-only and escapes note text", () => {
    const html = renderToStaticMarkup(<NoteWidget notes={[{ id: "x", text: '<img src=x onerror="alert(1)">' }]} />);
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
    expect(html).not.toContain("button");
    expect(html).not.toContain("textarea");
  });
  it("ignores malformed entries while preserving valid stored notes and timestamps", () => {
    const note = { id: "x", text: "متن", created_at: "2026-12-06T09:00:00Z" };
    expect(dashboardNotes({ notes: [null, {}, { id: "a", text: "" }, note] })).toEqual([note]);
  });
});
