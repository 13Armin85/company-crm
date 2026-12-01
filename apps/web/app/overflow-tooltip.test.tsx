import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SchemaDataGrid } from "@plane/ui";
import { AutoScrollText } from "./crm/auto-scroll-text";
import { isOverflowingText, tooltipPlacement } from "./overflow-tooltip";

describe("overflow text tooltip", () => {
  it("appears only for text that is actually clipped", () => {
    const box = { clientWidth: 120, scrollWidth: 180, clientHeight: 20, scrollHeight: 20 };
    expect(isOverflowingText(box, { textOverflow: "ellipsis", webkitLineClamp: "none" })).toBe(true);
    expect(isOverflowingText({ ...box, scrollWidth: 120 }, { textOverflow: "ellipsis", webkitLineClamp: "none" })).toBe(
      false
    );
    expect(isOverflowingText(box, { textOverflow: "clip", webkitLineClamp: "none" })).toBe(false);
  });

  it("keeps the tooltip within a narrow viewport and moves it above near the bottom", () => {
    const below = tooltipPlacement({ left: 0, right: 80, top: 20, bottom: 42 }, 320, 600);
    expect(below).toEqual({ left: 12, top: 52, above: false });
    const above = tooltipPlacement({ left: 250, right: 300, top: 550, bottom: 580 }, 320, 600);
    expect(above).toEqual({ left: 12, top: 540, above: true });
  });

  it("marks a data cell for one-line clipping while preserving its full text", () => {
    const text = "توضیح بلند یک رکورد برای نمایش در تولتیپ";
    const html = renderToStaticMarkup(<AutoScrollText>{text}</AutoScrollText>);
    expect(html).toContain('class="crm-auto-scroll"');
    expect(html).toContain(text);
  });

  it("wraps plain grid values in a clipped text element", () => {
    const html = renderToStaticMarkup(
      <SchemaDataGrid
        columns={[{ field: "subject", title: "موضوع", width: 200 }]}
        rows={[{ id: "one", subject: "عنوان بسیار بلند برای جدول" }]}
        selected={[]}
        onSelect={() => undefined}
        onColumnsChange={() => undefined}
        renderCell={(row) => row.subject}
      />
    );
    expect(html).toContain('class="schema-grid-text"');
    expect(html).toContain("عنوان بسیار بلند برای جدول");
  });
});
