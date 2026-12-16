export function DurationInput({
  days,
  hours,
  onDays,
  onHours,
  hideDays = false,
  daysOnly = false,
  legend = "مدت انجام از شروع کار",
}: {
  days: string;
  hours: string;
  onDays: (value: string) => void;
  onHours: (value: string) => void;
  hideDays?: boolean;
  daysOnly?: boolean;
  legend?: string;
}) {
  return (
    <fieldset className={`ticket-duration${daysOnly || hideDays ? " ticket-duration-single" : ""}`}>
      <legend>{legend}</legend>
      {!hideDays && (
        <label>
          <span>تعداد روز</span>
          <input
            aria-label="مدت انجام — روز"
            type="number"
            inputMode="numeric"
            dir="ltr"
            min="0"
            max="365"
            step="1"
            value={days}
            onChange={(event) => onDays(event.target.value)}
          />
        </label>
      )}
      {!daysOnly && (
        <label>
          <span>ساعت</span>
          <input
            aria-label="مدت انجام — ساعت"
            type="number"
            inputMode="numeric"
            dir="ltr"
            min="0"
            max="23"
            step="1"
            value={hours}
            onChange={(event) => onHours(event.target.value)}
          />
        </label>
      )}
      {daysOnly && (
        <p className="ticket-hint">
          روز بر اساس ساعت کاری مشترک محاسبه می‌شود: شنبه تا چهارشنبه ۸٫۵ ساعت و پنجشنبه ۴ ساعت؛ تعطیلی و مرخصی از تایمر
          حذف می‌شوند.
        </p>
      )}
    </fieldset>
  );
}
