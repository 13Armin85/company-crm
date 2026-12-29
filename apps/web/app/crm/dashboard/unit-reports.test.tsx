import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { canAccessPath } from "../access/permission-map";
import type { DayPayload, ReportItem } from "../api/reports";
import { UnitReportContent, UnitReportsWidget } from "./unit-reports";

vi.mock("./api", () => ({
  useUnitReportDay: () => ({ data: { date: "2026-12-28", count: 0 } }),
}));

const row: ReportItem = {
  id: "work",
  kind: "done",
  text: "بررسی درخواست",
  needs_help: false,
  issue: { id: "ticket", title: "به‌روزرسانی سامانه", number: "TKT-17" },
  project: null,
  effort_minutes: null,
  source_kind: "issue",
  source_id: "ticket",
  worked_seconds: 30_600,
  time_source: "timer",
};

const day: DayPayload = {
  date: "2026-12-28",
  date_text: "۷ دی ۱۴۰۵",
  weekday: "دوشنبه",
  today: "2026-12-28",
  person: { id: "person", name: "عضو واحد" },
  is_mine: false,
  schedule: {
    is_working: true,
    start: "07:30",
    end: "16:00",
    breaks: [],
    work_mode: "",
    source: "",
    label: "روز کاری",
  },
  leaves: [],
  events: [],
  presence: null,
  requirement: "required",
  requirement_text: "گزارش این روز لازم است.",
  report: {
    id: "report",
    status: "submitted",
    status_label: "ثبت‌شده",
    revision: 1,
    submitted_at: "2026-12-28T12:15:00Z",
    first_submitted_at: "2026-12-28T12:15:00Z",
    is_late: false,
    items: [
      row,
      {
        ...row,
        id: "phone",
        kind: "phone",
        text: "تماس با مشتری",
        worked_seconds: null,
        time_source: "phone",
        start_time: "09:15",
        end_time: "09:45",
      },
      { ...row, id: "created", kind: "created", text: "تیکت جدید" },
    ],
  },
  locked: false,
  lock_text: "",
  editable_until: null,
  editable_until_text: "",
  deadline_text: "",
  effort_label: "",
  can: { edit: false },
};

describe("unit daily reports in the dashboard", () => {
  it("shows the selected Persian day and provides accessible navigation even with no reports", () => {
    const html = renderToStaticMarkup(<UnitReportsWidget />);
    expect(html).toContain("دوشنبه");
    expect(html).toContain("۷ دی ۱۴۰۵");
    expect(html).toContain('aria-label="روز قبل"');
    expect(html).toContain('aria-label="روز بعد"');
    expect(html).toContain("<span>روز قبل</span>");
    expect(html).toContain("<span>روز بعد</span>");
    expect(html).toContain('aria-label="تاریخ گزارش"');
    expect(html).toContain("امروز");
  });

  it("opens the dashboard for the organizational capability alone", () => {
    expect(canAccessPath("/", (permission) => permission === "Dashboard.UnitReports.View")).toBe(true);
    expect(canAccessPath("/", (permission) => permission === "Report.ViewAll")).toBe(false);
  });

  it("shows grouped report text, the saved work time and the original call interval in read-only form", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <UnitReportContent day={day} />
      </MemoryRouter>
    );
    expect(html).toContain("۷ دی ۱۴۰۵");
    expect(html).toContain("۸ ساعت و ۳۰ دقیقه");
    expect(html).toContain("۰۹:۱۵");
    expect(html).toContain("۰۹:۴۵");
    expect(html).toContain("تماس با مشتری");
    expect(html).toContain("تیکت جدید");
    expect(html).toContain('href="/entities/ticket/ticket"');
    expect(html).not.toContain("<textarea");
    expect(html).not.toContain("ذخیره");
  });

  it("keeps the submitted badge and explains why restricted items are hidden", () => {
    const report = { ...day.report!, items: [], restricted_item_count: 2 };
    const html = renderToStaticMarkup(<UnitReportContent day={{ ...day, report }} />);
    expect(html).toContain("ثبت‌شده");
    expect(html).toContain("۲ مورد از گزارش محدودیت دسترسی دارد.");
    expect(html).not.toContain("برای این روز گزارشی ثبت نشده است.");
  });
});
