export function DurationInput({
  days,
  hours,
  onDays,
  onHours,
}: {
  days: string;
  hours: string;
  onDays: (value: string) => void;
  onHours: (value: string) => void;
}) {
  return (
    <fieldset className="ticket-duration">
      <legend>مدت انجام از شروع کار</legend>
      <label>
        روز
        <input
          aria-label="مدت انجام — روز"
          type="number"
          min="0"
          max="365"
          step="1"
          value={days}
          onChange={(event) => onDays(event.target.value)}
        />
      </label>
      <label>
        ساعت
        <input
          aria-label="مدت انجام — ساعت"
          type="number"
          min="0"
          max="23"
          step="1"
          value={hours}
          onChange={(event) => onHours(event.target.value)}
        />
      </label>
    </fieldset>
  );
}
