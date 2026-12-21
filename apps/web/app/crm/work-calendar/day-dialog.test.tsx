import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { WorkCalendarDayDialog } from "./day-dialog";
import { ALL_LAYERS } from "./model";

vi.mock("@headlessui/react", async (importOriginal) => {
  const original = await importOriginal<typeof import("@headlessui/react")>();
  return {
    ...original,
    Dialog: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
    DialogPanel: ({ children, ...props }: React.HTMLAttributes<HTMLDivElement>) => <div {...props}>{children}</div>,
    DialogTitle: ({ children }: { children: React.ReactNode }) => <h2>{children}</h2>,
  };
});

vi.mock("../api/work-calendar", () => {
  const mutation = () => ({ mutate: vi.fn(), isPending: false });
  return {
    useWorkCalendar: () => ({
      data: {
        user: { id: "u1", name: "علی" },
        time_zone: "Asia/Tehran",
        today: "2026-11-24",
        restricted: false,
        can_edit: true,
        can_schedule: true,
        events: [
          {
            id: "event-1",
            starts_at: "2026-11-24T09:00:00+03:30",
            ends_at: "2026-11-24T10:00:00+03:30",
            all_day: false,
            status: "planned",
            label: "جلسه",
            restricted: false,
            title: "جلسه تیم",
            can_manage: true,
            can_copy: true,
            can_add_to_widget: true,
          },
        ],
        is_self: true,
      },
      isLoading: false,
    }),
    useWorkCalendarPeople: () => ({ data: { people: [] } }),
    usePendingActivities: () => ({ data: [] }),
    useScheduleVersions: () => ({ data: [] }),
    useCompanyScheduleVersions: () => ({ data: [] }),
    useSaveCompanySchedule: mutation,
    useCreateWorkEvent: mutation,
    useUpdateWorkEvent: mutation,
    useCancelWorkEvent: mutation,
    useCopyWorkEvent: mutation,
    useCreateScheduleException: mutation,
    useSaveScheduleVersion: mutation,
    useDeclarePresence: mutation,
    useCancelPresence: mutation,
    useConfirmActivity: mutation,
    useSaveWorkHoliday: mutation,
  };
});

vi.mock("../api/event-widget", () => ({ useAddEventWidget: () => ({ mutate: vi.fn(), isPending: false }) }));

describe("work calendar day dialog", () => {
  it("shows a company calendar without a person picker", () => {
    const html = renderToStaticMarkup(
      <WorkCalendarDayDialog
        company
        date="2026-11-24"
        personId=""
        onPersonChange={() => undefined}
        layers={ALL_LAYERS}
        onLayersChange={() => undefined}
        onClose={() => undefined}
      />
    );
    expect(html).toContain("رویدادهای من و ساعت کاری شرکت");
    expect(html).not.toContain("برنامهٔ علی");
  });
  it("shows a clear navigation and the selected day's content", () => {
    const html = renderToStaticMarkup(
      <WorkCalendarDayDialog
        date="2026-11-24"
        personId=""
        onPersonChange={() => undefined}
        layers={ALL_LAYERS}
        onLayersChange={() => undefined}
        onClose={() => undefined}
      />
    );
    expect(html).toContain('class="work-day-layout"');
    expect(html).toContain('aria-label="بخش‌های روز"');
    expect(html).toContain("برنامهٔ روز");
    expect(html).toContain("ثبت رویداد");
    expect(html).toContain("برنامهٔ هفتگی");
    expect(html).toContain("نمایش تقویم");
    expect(html).toContain("برنامهٔ علی");
    expect(html).toContain("جلسه تیم");
    expect(html).toContain("ویرایش");
    expect(html).toContain('aria-label="ویرایش رویداد جلسه تیم"');
    expect(html).toContain('aria-label="حذف رویداد جلسه تیم"');
    expect(html).toContain("انتقال به روز دیگر");
    expect(html).toContain("ثبت در ویجت رویدادها");
  });
});
