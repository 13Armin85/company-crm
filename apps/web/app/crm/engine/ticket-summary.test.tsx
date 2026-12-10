import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { EntityRecordSummary } from "./record-summary";

vi.mock("./api", () => ({
  useEngineQuery: () => ({
    data: {
      columns: 2,
      labels: {},
      fields: [
        { field: "title", field_code: "title", title: "عنوان", value: "تیکت آزمایشی" },
        { field: "state_alias", field_code: "ticket_state", title: "وضعیت تیکت", value: "باز" },
        { field: "due_date", field_code: "due_date", title: "تاریخ اتمام", value: "2026-12-08" },
        { field: "assignee", field_code: "assignee", title: "گیرنده", value: "عضو نمونه" },
        { field: "custom_subsystem", field_code: "custom_subsystem", title: "زیرسیستم", value: "انبار" },
      ],
    },
  }),
}));
vi.mock("./view-value", () => ({ ViewValue: ({ value }: { value: string }) => <span>{value}</span> }));
describe("compact ticket overview", () => {
  it("keeps receiver and custom fields while removing facts already displayed by the header/deadline", () => {
    const html = renderToStaticMarkup(
      <EntityRecordSummary code="ticket" id="record" excludeFields={new Set(["title", "ticket_state", "due_date"])} />
    );
    for (const text of ["گیرنده", "عضو نمونه", "زیرسیستم", "انبار"]) expect(html).toContain(text);
    for (const text of ["تیکت آزمایشی", "وضعیت تیکت", "تاریخ اتمام", "خلاصه تیکت"]) expect(html).not.toContain(text);
  });
  it("leaves the full summary available for other pages", () => {
    const html = renderToStaticMarkup(<EntityRecordSummary code="customer" id="record" />);
    expect(html).toContain("خلاصه اطلاعات");
    expect(html).toContain("تیکت آزمایشی");
    expect(html).toContain("وضعیت تیکت");
  });
});
