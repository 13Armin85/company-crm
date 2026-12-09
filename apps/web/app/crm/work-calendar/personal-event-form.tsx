import { useState } from "react";
import { PersianDatePicker } from "@plane/ui";
import { Check, X } from "lucide-react";
import "../../../styles/events.css";

export function PersonalEventForm({
  initialTitle = "",
  initialDate = "",
  timeZone,
  busy = false,
  onSubmit,
  onCancel,
}: {
  initialTitle?: string;
  initialDate?: string;
  timeZone?: string;
  busy?: boolean;
  onSubmit: (value: { title: string; date: string }) => void;
  onCancel?: () => void;
}) {
  const [title, setTitle] = useState(initialTitle);
  const [date, setDate] = useState(initialDate);
  return (
    <form
      className="personal-event-form"
      aria-label={initialTitle ? "ویرایش رویداد شخصی" : "ثبت رویداد شخصی"}
      onSubmit={(event) => {
        event.preventDefault();
        if (title.trim() && date && !busy) onSubmit({ title: title.trim(), date });
      }}
    >
      <fieldset disabled={busy}>
        <label className="personal-event-title-field">
          <span>عنوان رویداد</span>
          <input
            aria-label="عنوان رویداد"
            value={title}
            maxLength={200}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="چه رویدادی در پیش دارید؟"
            required
          />
        </label>
        <PersianDatePicker label="تاریخ رویداد" value={date} onChange={setDate} timeZone={timeZone} required />
      </fieldset>
      <footer>
        <button type="submit" className="is-primary" disabled={busy || !title.trim() || !date}>
          <Check size={15} /> {busy ? "در حال ذخیره…" : initialTitle ? "ذخیره تغییرات" : "ثبت رویداد"}
        </button>
        {onCancel && (
          <button type="button" disabled={busy} onClick={onCancel}>
            <X size={15} /> انصراف
          </button>
        )}
      </footer>
    </form>
  );
}
