import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { EventDetailsContent } from "./event-details-dialog";

it("shows the creator, invitation author, complete dates, participant provenance and event details", () => {
  const html = renderToStaticMarkup(
    <EventDetailsContent
      event={{
        id: "event",
        restricted: false,
        label: "جلسه",
        kind: "meeting",
        title: "جلسه طراحی",
        description: "بررسی نیازمندی‌ها",
        private_note: "یادداشت جلسه",
        status: "planned",
        all_day: false,
        starts_at: "2027-01-09T10:00:00+03:30",
        ends_at: "2027-01-09T11:00:00+03:30",
        created_at: "2027-01-08T09:00:00+03:30",
        updated_at: "2027-01-08T10:00:00+03:30",
        creator: { id: "creator", name: "سازنده نمونه" },
        is_creator: false,
        added_by: { id: "inviter", name: "دعوت‌کننده نمونه" },
        added_at: "2027-01-08T09:30:00+03:30",
        participants: [
          {
            id: "participant",
            name: "عضو نمونه",
            added_by: { id: "inviter", name: "دعوت‌کننده نمونه" },
            added_at: "2027-01-08T09:30:00+03:30",
          },
        ],
      }}
    />
  );
  for (const text of [
    "جلسه طراحی",
    "بررسی نیازمندی‌ها",
    "یادداشت جلسه",
    "سازنده نمونه",
    "دعوت‌کننده نمونه",
    "عضو نمونه",
    "تاریخ ایجاد",
    "شروع رویداد",
    "پایان رویداد",
    "تاریخ اضافه‌شدن شما",
    "۶۰ دقیقه",
  ])
    expect(html).toContain(text);
  expect(html).toContain("فقط برای سازنده و اعضای انتخاب‌شده");
});

it("explains creator-only events without inventing an invitation or a creator name", () => {
  const html = renderToStaticMarkup(
    <EventDetailsContent
      event={{
        id: "event",
        restricted: false,
        label: "رویداد",
        title: "یادآوری",
        starts_at: "2027-01-09T00:00:00+03:30",
        ends_at: "2027-01-10T00:00:00+03:30",
        all_day: true,
        status: "cancelled",
        cancel_reason: "تغییر برنامه",
        is_creator: true,
        participants: [],
      }}
    />
  );
  expect(html).toContain("شما سازندهٔ این رویداد هستید");
  expect(html).toContain("این رویداد فقط برای سازنده است");
  expect(html).toContain("تمام روز");
  expect(html).toContain("تغییر برنامه");
  expect(html).toContain("ثبت نشده");
});
