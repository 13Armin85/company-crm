import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DesignerFieldCard } from "./designer-field-card";

describe("form builder field cards", () => {
  it("shows a required core field without introducing editable preview controls", () => {
    const html = renderToStaticMarkup(<DesignerFieldCard title="عنوان تیکت" required locked />);
    expect(html).toContain("عنوان تیکت");
    expect(html).toContain('aria-label="اجباری"');
    expect(html).toContain('aria-label="فیلد هسته‌ای"');
    expect(html).not.toContain("<input");
    expect(html).not.toContain("<button");
  });
  it("distinguishes choice controls and long answers", () => {
    expect(renderToStaticMarkup(<DesignerFieldCard title="گیرنده" kind="user" />)).toContain("انتخاب کنید…");
    expect(renderToStaticMarkup(<DesignerFieldCard title="شرح" kind="long_text" />)).toContain("is-multiline");
  });
});
