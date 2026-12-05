import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router";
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
  it("renders a plain title row inside a router without navigation queries or decorative icons", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <PageHeader title="کارها" actions={<button>کار جدید</button>} />
      </MemoryRouter>
    );
    expect(html).toContain("page-header-minimal");
    expect(html).not.toContain("page-header-icon");
    expect(html).not.toContain("<svg");
    expect(html).toContain("کار جدید");
  });
});
