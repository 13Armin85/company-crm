import { useState } from "react";
import { CalendarCheck, Check, ChevronLeft, Plus } from "lucide-react";
import { zonedDateTime } from "@plane/ui";
import { useAddEventWidget, useCompleteEventWidget, useEventWidget } from "../api/event-widget";
import type { EventWidgetItem, EventWidgetPage } from "../api/event-widget";
import { ErrorState } from "../error-state";
import { errorMessage } from "../api";
import { persianDate } from "../utils";
import { PersonalEventForm } from "../work-calendar/personal-event-form";
import { EventDetailsDialog } from "../work-calendar/event-details-dialog";
import { WorkCalendarDayDialog } from "../work-calendar/day-dialog";
import { ALL_LAYERS } from "../work-calendar/model";
import type { LayerId } from "../work-calendar/model";
import "../../../styles/events.css";

export function eventWidgetRows(pages: EventWidgetPage[]): EventWidgetItem[] {
  const seen = new Set<string>();
  return pages
    .flatMap((page) => page.results)
    .filter((row) => {
      if (seen.has(row.event.id)) return false;
      seen.add(row.event.id);
      return true;
    });
}

export function EventList({
  items,
  busy,
  onToggle,
  onOpen,
  onDetails,
}: {
  items: EventWidgetItem[];
  busy?: boolean;
  onToggle: (item: EventWidgetItem) => void;
  onOpen: (item: EventWidgetItem) => void;
  onDetails?: (item: EventWidgetItem) => void;
}) {
  return (
    <ol className="dashboard-event-list" aria-label="فهرست رویدادها">
      {items.map((item) => (
        <li key={item.id} data-event-id={item.event.id} className={item.completed ? "is-completed" : ""}>
          <label
            className="dashboard-event-check"
            data-tooltip={item.completed ? "بازگرداندن به رویدادهای انجام‌نشده" : "علامت‌زدن به‌عنوان انجام‌شده"}
          >
            <input
              type="checkbox"
              checked={item.completed}
              disabled={busy}
              aria-label={`${item.completed ? "بازگشت به انجام‌نشده" : "انجام شد"}: ${item.event.title}`}
              onChange={() => onToggle(item)}
            />
            {item.completed && <Check size={16} strokeWidth={2.5} aria-hidden="true" />}
          </label>
          <button
            type="button"
            className="dashboard-event-open"
            onClick={() => onOpen(item)}
            aria-label={`باز کردن رویداد ${item.event.title}`}
          >
            <strong>{item.event.title || item.event.label}</strong>
            <time dateTime={item.event.starts_at}>{persianDate(item.event.starts_at, { year: "numeric" })}</time>
          </button>
          <ChevronLeft size={15} className="dashboard-event-chevron" aria-hidden="true" />
          <button type="button" className="dashboard-event-details" onClick={() => (onDetails || onOpen)(item)}>
            اطلاعات بیشتر
          </button>
        </li>
      ))}
    </ol>
  );
}

export function EventsWidget() {
  const result = useEventWidget();
  const add = useAddEventWidget();
  const complete = useCompleteEventWidget();
  const [adding, setAdding] = useState(false);
  const [openDate, setOpenDate] = useState<string | null>(null);
  const [detailEventId, setDetailEventId] = useState<string | null>(null);
  const [personId, setPersonId] = useState("");
  const [layers, setLayers] = useState<Set<LayerId>>(ALL_LAYERS);
  const pages = result.data?.pages || [];
  const items = eventWidgetRows(pages);
  const zone = pages[0]?.time_zone || "Asia/Tehran";
  const canCreate = pages[0]?.can_create === true;
  if (result.isPending)
    return (
      <div className="dashboard-events-loading" role="status">
        در حال دریافت رویدادها…
      </div>
    );
  if (result.isError)
    return (
      <ErrorState
        message={errorMessage(result.error, "دریافت رویدادها انجام نشد")}
        onRetry={() => void result.refetch()}
      />
    );
  return (
    <section className="dashboard-events" aria-label="رویدادهای من">
      <div className="dashboard-events-toolbar">
        <span>برنامه‌ها و یادآوری‌های شما</span>
        {canCreate && !adding && (
          <button type="button" onClick={() => setAdding(true)}>
            <Plus size={15} /> افزودن رویداد
          </button>
        )}
      </div>
      {adding && (
        <PersonalEventForm
          initialDate={zonedDateTime(new Date(), zone)?.date || ""}
          timeZone={zone}
          busy={add.isPending}
          onSubmit={(value) => add.mutate(value, { onSuccess: () => setAdding(false) })}
          onCancel={() => setAdding(false)}
        />
      )}
      {items.length ? (
        <EventList
          items={items}
          busy={complete.isPending}
          onToggle={(item) => complete.mutate({ event_id: item.event.id, completed: !item.completed })}
          onDetails={(item) => setDetailEventId(item.event.id)}
          onOpen={(item) => {
            setPersonId("");
            setOpenDate(zonedDateTime(item.event.starts_at, zone)?.date || null);
          }}
        />
      ) : (
        !adding && (
          <div className="dashboard-events-empty">
            <CalendarCheck size={30} />
            <strong>هنوز رویدادی اضافه نکرده‌اید</strong>
            <p>رویداد تازه ثبت کنید یا از تقویم به این فهرست اضافه کنید.</p>
          </div>
        )
      )}
      {result.hasNextPage && (
        <button
          type="button"
          className="dashboard-events-more"
          disabled={result.isFetchingNextPage}
          onClick={() => void result.fetchNextPage()}
        >
          {result.isFetchingNextPage ? "در حال دریافت…" : "نمایش رویدادهای بیشتر"}
        </button>
      )}
      {openDate && (
        <WorkCalendarDayDialog
          date={openDate}
          personId={personId}
          onPersonChange={setPersonId}
          layers={layers}
          onLayersChange={setLayers}
          onClose={() => setOpenDate(null)}
        />
      )}
      {detailEventId && <EventDetailsDialog eventId={detailEventId} onClose={() => setDetailEventId(null)} />}
    </section>
  );
}
