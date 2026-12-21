import { Dialog, DialogPanel, DialogTitle } from "@headlessui/react";
import { zonedDateTime } from "@plane/ui";
import {
  CalendarDays,
  CalendarPlus,
  ChevronLeft,
  Clock3,
  CalendarRange,
  Pencil,
  Trash2,
  ListFilter,
  SlidersHorizontal,
  ListPlus,
  X,
  Info,
} from "lucide-react";
import { useState } from "react";
import {
  useCancelPresence,
  useCancelWorkEvent,
  useCopyWorkEvent,
  useConfirmActivity,
  useCreateScheduleException,
  useCreateWorkEvent,
  useUpdateWorkEvent,
  useDeclarePresence,
  usePendingActivities,
  useSaveScheduleVersion,
  useScheduleVersions,
  useWorkCalendar,
  useWorkCalendarPeople,
  useSaveWorkHoliday,
  useCompanyScheduleVersions,
  useSaveCompanySchedule,
} from "../api/work-calendar";
import type { WorkEventView } from "../api/work-calendar";
import { useAddEventWidget } from "../api/event-widget";
import { EventCopyForm } from "./event-copy-form";
import { EventDetailsDialog } from "./event-details-dialog";
import { persianDate } from "../utils";
import {
  ExceptionForm,
  LayerFilter,
  PendingConfirmations,
  PresenceToday,
  WeeklyScheduleEditor,
  WorkEventForm,
} from "./components";
import { touchesCalendarDay } from "./model";
import type { LayerId } from "./model";

type Section = "day" | "event" | "exception" | "schedule" | "settings";

export function WorkCalendarDayDialog({
  company = false,
  initialSection = "day",
  date,
  personId,
  layers,
  onLayersChange,
  onClose,
}: {
  company?: boolean;
  initialSection?: Section;
  date: string;
  personId: string;
  onPersonChange: (id: string) => void;
  layers: Set<LayerId>;
  onLayersChange: (layers: Set<LayerId>) => void;
  onClose: () => void;
}) {
  const { data: calendar, isLoading } = useWorkCalendar(
    company ? undefined : personId || undefined,
    date,
    date,
    company ? "company" : "person"
  );
  const { data: peopleData } = useWorkCalendarPeople();
  const { data: pending = [] } = usePendingActivities();
  const { data: versions = [] } = useScheduleVersions(personId || undefined, Boolean(calendar?.can_edit));
  const { data: companyVersions = [] } = useCompanyScheduleVersions(Boolean(company && calendar?.can_manage_schedule));
  const saveCompany = useSaveCompanySchedule();
  const createEvent = useCreateWorkEvent();
  const updateEvent = useUpdateWorkEvent();
  const cancelEvent = useCancelWorkEvent();
  const copyEvent = useCopyWorkEvent();
  const addToWidget = useAddEventWidget();
  const createException = useCreateScheduleException();
  const saveVersion = useSaveScheduleVersion();
  const declare = useDeclarePresence();
  const cancelPresence = useCancelPresence();
  const confirm = useConfirmActivity();
  const holiday = useSaveWorkHoliday();
  const [holidayTitle, setHolidayTitle] = useState("");
  const [section, setSection] = useState<Section>(initialSection);
  const [editingEvent, setEditingEvent] = useState<WorkEventView | null>(null);
  const [deletingEvent, setDeletingEvent] = useState<WorkEventView | null>(null);
  const [copyingEvent, setCopyingEvent] = useState<WorkEventView | null>(null);
  const [detailEventId, setDetailEventId] = useState<string | null>(null);
  const [deleteReason, setDeleteReason] = useState("");
  const zone = calendar?.time_zone;
  const events =
    calendar?.events.filter(
      (event) =>
        event.status !== "cancelled" && touchesCalendarDay(event.starts_at, event.ends_at, date, zone || "Asia/Tehran")
    ) ?? [];
  const dayPending = pending.filter((item) => zonedDateTime(item.starts_at, zone)?.date === date);
  const scheduleVersions = company
    ? companyVersions.filter((version) => !calendar?.shared_from || version.effective_from >= calendar.shared_from)
    : versions;
  const latest = company
    ? scheduleVersions
        .filter((version) => version.effective_from <= date && (!version.effective_to || version.effective_to >= date))
        // oxlint-disable-next-line unicorn/no-array-sort -- Filter creates a private copy; retain ES2022 support.
        .sort((a, b) => b.effective_from.localeCompare(a.effective_from))[0]
    : (scheduleVersions.find((version) => !version.effective_to) ?? scheduleVersions[0]);
  const people = peopleData?.people ?? [];
  const participants = people.length
    ? people
    : calendar
      ? [
          {
            id: calendar.user.id,
            name: calendar.user.name,
            relation: "self" as const,
            can_view: true,
            can_edit: false,
            can_schedule: true,
          },
        ]
      : [];
  const tabs = [
    { id: "day", label: "برنامهٔ روز", hint: "رویدادها و وضعیت", icon: CalendarDays, visible: true },
    {
      id: "event",
      label: "ثبت رویداد",
      hint: "جلسه، مأموریت و رویداد",
      icon: CalendarPlus,
      visible: Boolean(calendar?.can_schedule || editingEvent),
    },
    {
      id: "exception",
      label: "استثنای روز",
      hint: "تغییر برنامهٔ این روز",
      icon: Clock3,
      visible: Boolean(calendar?.can_edit),
    },
    {
      id: "schedule",
      label: company ? "ساعت کاری شرکت" : "برنامهٔ هفتگی",
      hint: "ساعت کار روزهای هفته",
      icon: CalendarRange,
      visible: Boolean(calendar?.can_edit || calendar?.can_manage_schedule),
    },
    { id: "settings", label: "نمایش تقویم", hint: "فرد و لایه‌های نمایشی", icon: ListFilter, visible: true },
  ] as const;
  const currentTab = tabs.find((tab) => tab.id === section) ?? tabs[0];

  return (
    <Dialog open onClose={onClose} className="work-day-dialog">
      <div className="work-day-backdrop" aria-hidden="true" />
      <DialogPanel className="work-day-panel" dir="rtl">
        <header className="work-day-header">
          <div className="work-day-header-copy">
            <span className="work-day-eyebrow">
              <CalendarDays size={15} aria-hidden="true" /> تقویم کاری
            </span>
            <DialogTitle>{persianDate(date, { weekday: "long", year: "numeric" })}</DialogTitle>
            <p>
              {company
                ? "رویدادهای من و ساعت کاری شرکت"
                : calendar?.user.name
                  ? `برنامهٔ ${calendar.user.name}`
                  : "جزئیات و برنامهٔ روز انتخاب‌شده"}
            </p>
          </div>
          <button type="button" className="work-day-close" aria-label="بستن" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        {isLoading ? (
          <p className="work-day-state">در حال دریافت برنامهٔ روز…</p>
        ) : !calendar ? (
          <p className="work-day-state" role="alert">
            دریافت برنامهٔ این روز انجام نشد.
          </p>
        ) : (
          <div className="work-day-layout">
            <nav className="work-day-tabs" aria-label="بخش‌های روز">
              {tabs
                .filter((tab) => tab.visible)
                .map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    className={section === tab.id ? "active" : ""}
                    aria-current={section === tab.id ? "page" : undefined}
                    onClick={() => {
                      if (tab.id === "event") setEditingEvent(null);
                      setSection(tab.id);
                    }}
                  >
                    <tab.icon size={18} aria-hidden="true" />
                    <span>
                      <strong>{tab.label}</strong>
                      <small>{tab.hint}</small>
                    </span>
                    <ChevronLeft className="work-day-tab-arrow" size={16} aria-hidden="true" />
                  </button>
                ))}
            </nav>
            <div className="work-day-content" key={section}>
              <div className="work-day-section-head">
                <span className="work-day-section-icon">
                  <currentTab.icon size={21} aria-hidden="true" />
                </span>
                <div>
                  <h3>{currentTab.label}</h3>
                  <p>
                    {currentTab.hint} · {persianDate(date)}
                  </p>
                </div>
              </div>
              {section === "day" && (
                <div className="work-day-overview">
                  <p>تقویم مشترک شرکت؛ ساعت کاری و تعطیلات برای همه یکسان است.</p>
                  {calendar.holidays
                    ?.filter((row) => row.date === date)
                    .map((row) => (
                      <p role="status" key={row.date}>
                        <strong>تعطیل: {row.title}</strong>
                      </p>
                    ))}
                  {calendar.can_manage_holidays && date >= calendar.today && (
                    <form
                      onSubmit={(event) => {
                        event.preventDefault();
                        holiday.mutate({ date, title: holidayTitle, is_active: true });
                      }}
                    >
                      <label>
                        عنوان تعطیلی مشترک{" "}
                        <input
                          value={holidayTitle}
                          maxLength={200}
                          onChange={(event) => setHolidayTitle(event.target.value)}
                        />
                      </label>
                      <button type="submit" disabled={!holidayTitle.trim() || holiday.isPending}>
                        ثبت تعطیلی این روز
                      </button>
                      {calendar.holidays?.some((row) => row.date === date && row.custom) && (
                        <button
                          type="button"
                          disabled={holiday.isPending}
                          onClick={() =>
                            holiday.mutate({
                              date,
                              title: holidayTitle.trim() || "لغو تعطیلی افزوده‌شده",
                              is_active: false,
                            })
                          }
                        >
                          لغو تعطیلی افزوده‌شده
                        </button>
                      )}
                    </form>
                  )}
                  <div className="work-day-summary">
                    <strong>{events.length.toLocaleString("fa-IR")} رویداد در این روز</strong>
                    {calendar.can_schedule && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingEvent(null);
                          setSection("event");
                        }}
                      >
                        <CalendarPlus size={16} /> ثبت رویداد
                      </button>
                    )}
                  </div>
                  {calendar.restricted && (
                    <p className="work-day-state">
                      جزئیات برنامهٔ این فرد محرمانه است و فقط بازه‌های در دسترس بودن نمایش داده می‌شود.
                    </p>
                  )}
                  {events.length ? (
                    <ol className="work-day-events">
                      {events.map((event) => (
                        <li key={event.id}>
                          <span className="work-day-event-marker" />
                          <div>
                            <strong>{event.title || event.label}</strong>
                            <small>{event.description || event.label}</small>
                          </div>
                          <time dateTime={event.starts_at}>
                            <Clock3 size={14} /> {persianDate(event.starts_at, { hour: "2-digit", minute: "2-digit" })}
                          </time>
                          {!event.restricted && (
                            <button
                              type="button"
                              className="work-day-event-edit"
                              onClick={() => setDetailEventId(event.id)}
                            >
                              <Info size={15} /> اطلاعات بیشتر
                            </button>
                          )}
                          {!event.restricted && (event.can_manage || event.can_copy || event.can_add_to_widget) && (
                            <div className="work-day-event-actions">
                              {event.can_copy && (
                                <button
                                  type="button"
                                  className="work-day-event-edit"
                                  onClick={() => {
                                    setCopyingEvent(event);
                                    setDeletingEvent(null);
                                  }}
                                >
                                  <CalendarPlus size={15} /> انتقال به روز دیگر
                                </button>
                              )}
                              {event.can_add_to_widget && (
                                <button
                                  type="button"
                                  className="work-day-event-edit"
                                  disabled={event.in_events_widget || addToWidget.isPending}
                                  onClick={() => addToWidget.mutate({ event_id: event.id })}
                                >
                                  <ListPlus size={15} />{" "}
                                  {event.in_events_widget ? "در ویجت رویدادها ثبت شده" : "ثبت در ویجت رویدادها"}
                                </button>
                              )}
                              {event.can_manage && (
                                <>
                                  <button
                                    type="button"
                                    className="work-day-event-edit"
                                    aria-label={`ویرایش رویداد ${event.title || event.label}`}
                                    onClick={() => {
                                      setEditingEvent(event);
                                      setSection("event");
                                    }}
                                  >
                                    <Pencil size={15} aria-hidden="true" /> ویرایش
                                  </button>
                                  <button
                                    type="button"
                                    className="work-day-event-delete"
                                    aria-label={`حذف رویداد ${event.title || event.label}`}
                                    onClick={() => {
                                      setDeletingEvent(event);
                                      setDeleteReason("");
                                    }}
                                  >
                                    <Trash2 size={15} aria-hidden="true" /> حذف
                                  </button>
                                </>
                              )}
                            </div>
                          )}
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <p className="work-day-state">برای این روز هنوز رویدادی ثبت نشده است.</p>
                  )}
                  {copyingEvent && (
                    <EventCopyForm
                      key={copyingEvent.id}
                      event={copyingEvent}
                      timeZone={zone}
                      busy={copyEvent.isPending}
                      onSubmit={(value) => copyEvent.mutate(value, { onSuccess: () => setCopyingEvent(null) })}
                      onCancel={() => setCopyingEvent(null)}
                    />
                  )}
                  {deletingEvent && (
                    <div className="work-day-delete-confirm" role="group" aria-label="تأیید حذف رویداد">
                      <strong>حذف رویداد «{deletingEvent.title || deletingEvent.label}»</strong>
                      <p>این رویداد لغو می‌شود و سابقهٔ آن باقی می‌ماند. دلیل حذف را بنویسید.</p>
                      <label>
                        <span>دلیل حذف</span>
                        <textarea
                          value={deleteReason}
                          maxLength={2000}
                          onChange={(event) => setDeleteReason(event.target.value)}
                        />
                      </label>
                      <div className="work-day-delete-actions">
                        <button type="button" className="work-day-event-edit" onClick={() => setDeletingEvent(null)}>
                          انصراف
                        </button>
                        <button
                          type="button"
                          className="work-day-event-delete is-confirm"
                          disabled={!deleteReason.trim() || cancelEvent.isPending}
                          onClick={() =>
                            cancelEvent.mutate(
                              { id: deletingEvent.id, reason: deleteReason.trim() },
                              { onSuccess: () => setDeletingEvent(null) }
                            )
                          }
                        >
                          <Trash2 size={15} aria-hidden="true" /> حذف رویداد
                        </button>
                      </div>
                    </div>
                  )}
                  {date === calendar.today && calendar.is_self && (
                    <PresenceToday
                      state={calendar.presence_today}
                      busy={declare.isPending || cancelPresence.isPending}
                      onDeclare={() => declare.mutate()}
                      onCancel={(id) => cancelPresence.mutate({ id })}
                    />
                  )}
                  {dayPending.length > 0 && (
                    <PendingConfirmations
                      items={dayPending}
                      busy={confirm.isPending}
                      onConfirm={(item, outcome, summary) =>
                        confirm.mutate({ source_type: item.source_type, source_id: item.source_id, outcome, summary })
                      }
                    />
                  )}
                </div>
              )}
              {section === "event" && (calendar.can_schedule || editingEvent) && (
                <WorkEventForm
                  key={editingEvent?.id || `${date}-${calendar.user.id}`}
                  initial={editingEvent || undefined}
                  fixedDate={editingEvent ? undefined : date}
                  people={participants}
                  defaultParticipant={calendar.user.id}
                  timeZone={zone}
                  saving={createEvent.isPending || updateEvent.isPending}
                  onCancel={() => {
                    setEditingEvent(null);
                    setSection("day");
                  }}
                  onSubmit={(payload) => {
                    const done = () => {
                      setEditingEvent(null);
                      setSection("day");
                    };
                    if (editingEvent) updateEvent.mutate({ id: editingEvent.id, ...payload }, { onSuccess: done });
                    else createEvent.mutate(payload, { onSuccess: done });
                  }}
                />
              )}
              {section === "exception" && calendar.can_edit && (
                <ExceptionForm
                  key={`${date}-${calendar.user.id}`}
                  fixedDate={date}
                  minDate={calendar.can_edit_past ? undefined : calendar.today}
                  timeZone={zone}
                  saving={createException.isPending}
                  onCancel={() => setSection("day")}
                  onSubmit={(payload) =>
                    createException.mutate(
                      { user: calendar.user.id, ...payload },
                      { onSuccess: () => setSection("day") }
                    )
                  }
                />
              )}
              {section === "schedule" && (calendar.can_edit || calendar.can_manage_schedule) && (
                <WeeklyScheduleEditor
                  key={`${date}-${calendar.user.id}-${latest?.id ?? "default"}`}
                  initialDate={date}
                  initial={latest?.days.map((day) =>
                    Object.assign({}, day, { start: day.start ?? "08:00", end: day.end ?? "16:00" })
                  )}
                  minDate={calendar.can_edit_past ? undefined : calendar.today}
                  timeZone={zone}
                  saving={saveVersion.isPending || saveCompany.isPending}
                  onCancel={() => setSection("day")}
                  onSubmit={(payload) =>
                    company
                      ? saveCompany.mutate(payload, { onSuccess: () => setSection("day") })
                      : saveVersion.mutate(
                          { user: calendar.user.id, ...payload },
                          { onSuccess: () => setSection("day") }
                        )
                  }
                />
              )}
              {section === "settings" && (
                <div className="work-day-settings">
                  <div className="work-day-settings-title">
                    <SlidersHorizontal size={18} />
                    <strong>نمایش تقویم</strong>
                  </div>
                  <LayerFilter enabled={layers} onChange={onLayersChange} />
                </div>
              )}
            </div>
          </div>
        )}
      </DialogPanel>
      {detailEventId && <EventDetailsDialog eventId={detailEventId} onClose={() => setDetailEventId(null)} />}
    </Dialog>
  );
}
