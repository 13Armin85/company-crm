import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { EventList, eventWidgetRows } from "./events";
import { EventCopyForm } from "../work-calendar/event-copy-form";
import { PersonalEventForm } from "../work-calendar/personal-event-form";
import type { EventWidgetItem, EventWidgetPage } from "../api/event-widget";

const item = (id: string, title: string, completed = false): EventWidgetItem => ({
  id: `list-${id}`,
  completed,
  completed_at: completed ? "2026-12-09T08:00:00Z" : null,
  event: {
    id,
    title,
    label: "رویداد",
    starts_at: "2026-12-10T00:00:00+03:30",
    ends_at: "2026-12-11T00:00:00+03:30",
    all_day: true,
    status: "planned",
    restricted: false,
  },
});
const page = (results: EventWidgetItem[]): EventWidgetPage => ({
  results,
  page: 1,
  has_more: false,
  can_create: true,
  time_zone: "Asia/Tehran",
});

describe("calendar-linked events widget", () => {
  it("keeps the server order and gives each event an accessible completion toggle", () => {
    const html = renderToStaticMarkup(
      <EventList items={[item("a", "انجام‌نشده"), item("b", "انجام‌شده", true)]} onOpen={() => {}} onToggle={() => {}} />
    );
    expect(html.indexOf('data-event-id="a"')).toBeLessThan(html.indexOf('data-event-id="b"'));
    expect(html).toContain('class="is-completed"');
    expect(html.match(/type="checkbox"/g)).toHaveLength(2);
    expect(html.match(/checked=""/g)).toHaveLength(1);
    expect(html).toContain('dateTime="2026-12-10T00:00:00+03:30"');
    expect(html).toContain("باز کردن رویداد انجام‌نشده");
  });
  it("retains full event titles as text and safely escapes markup", () => {
    const title = '<img src=x onerror="alert(1)">';
    const html = renderToStaticMarkup(<EventList items={[item("a", title)]} onOpen={() => {}} onToggle={() => {}} />);
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;img");
  });
  it("does not repeat an event if concurrent changes place it on two loaded pages", () => {
    const first = item("a", "First"),
      second = item("b", "Second");
    const pages = [page([first]), page([first, second])];
    expect(eventWidgetRows(pages)).toEqual([first, second]);
    expect(pages[1].results).toHaveLength(2);
  });
  it("offers title and Persian date without asking for duration or participants", () => {
    const html = renderToStaticMarkup(<PersonalEventForm initialDate="2026-12-10" onSubmit={() => {}} />);
    expect(html).toContain("عنوان رویداد");
    expect(html).toContain("تاریخ رویداد");
    expect(html).toContain('maxLength="200"');
    expect(html).not.toContain("افراد مرتبط");
    expect(html).not.toContain('type="time"');
  });
  it("preserves the original by default and offers explicit removal only to its manager", () => {
    const event = { ...item("a", "نمونه").event, can_manage: true };
    const html = renderToStaticMarkup(
      <EventCopyForm event={event} busy={false} onSubmit={() => {}} onCancel={() => {}} />
    );
    expect(html).toContain("رویداد روز اصلی باقی می‌ماند");
    expect(html).toContain("رویداد از روز اصلی حذف شود");
    expect(html).not.toContain('checked=""');
    const restricted = renderToStaticMarkup(
      <EventCopyForm event={{ ...event, can_manage: false }} busy={false} onSubmit={() => {}} onCancel={() => {}} />
    );
    expect(restricted).not.toContain("رویداد از روز اصلی حذف شود");
    expect(restricted).toContain("فقط در تقویم شما");
  });
});
