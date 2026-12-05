import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { PageHeader } from "./primitives";

describe("compact page header", () => {
  it("keeps the title and commands without repeating section labels or descriptions", () => {
    const html = renderToStaticMarkup(
      <PageHeader title="پروژه‌ها" eyebrow="بخش تکراری" description="توضیح اضافی" actions={<button>ثبت جدید</button>} />
    );
    expect(html).toContain("پروژه‌ها");
    expect(html).toContain("ثبت جدید");
    expect(html).not.toContain("بخش تکراری");
    expect(html).not.toContain("توضیح اضافی");
  });
});
