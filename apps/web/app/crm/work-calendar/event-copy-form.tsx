import { useState } from "react";
import { CalendarPlus } from "lucide-react";
import { PersianDatePicker, zonedDateTime } from "@plane/ui";
import type { WorkEventView } from "../api/work-calendar";
import "../../../styles/events.css";

export function EventCopyForm({
  event,
  timeZone,
  busy,
  onSubmit,
  onCancel,
}: {
  event: WorkEventView;
  timeZone?: string;
  busy: boolean;
  onSubmit: (value: { id: string; date: string; remove_original: boolean }) => void;
  onCancel: () => void;
}) {
  const [date, setDate] = useState("");
  const [removeOriginal, setRemoveOriginal] = useState(false);
  const originalDate = zonedDateTime(event.starts_at, timeZone)?.date;
  const valid = Boolean(date && date !== originalDate);
  return (
    <form
      className="work-event-copy-form"
      aria-label="انتقال رویداد به روز دیگر"
      onSubmit={(submit) => {
        submit.preventDefault();
        if (valid && !busy) onSubmit({ id: event.id, date, remove_original: removeOriginal });
      }}
    >
      <strong>
        <CalendarPlus size={17} /> انتقال «{event.title || event.label}» به روز دیگر
      </strong>
      <p>یک نسخهٔ جدید در روز مقصد ثبت می‌شود و رویداد روز اصلی باقی می‌ماند.</p>
      {!event.can_manage && <p>نسخهٔ جدید فقط در تقویم شما ثبت می‌شود.</p>}
      <PersianDatePicker label="روز مقصد" value={date} onChange={setDate} timeZone={timeZone} required />
      {date === originalDate && (
        <p className="work-error" role="alert">
          روز مقصد باید با روز اصلی متفاوت باشد.
        </p>
      )}
      {event.can_manage && (
        <label className="work-check">
          <input
            type="checkbox"
            checked={removeOriginal}
            disabled={busy}
            onChange={(change) => setRemoveOriginal(change.target.checked)}
          />
          <span>رویداد از روز اصلی حذف شود</span>
        </label>
      )}
      <footer>
        <button type="submit" className="is-primary" disabled={!valid || busy}>
          {busy ? "در حال ثبت…" : "ثبت در روز مقصد"}
        </button>
        <button type="button" onClick={onCancel} disabled={busy}>
          انصراف
        </button>
      </footer>
    </form>
  );
}
