import { Tags } from "lucide-react";
import { toggleTicketType } from "./ticket-types";

export function WorkTypeFilters({
  options,
  selected,
  onChange,
  loading = false,
  error = false,
  onRetry,
}: {
  options: { code: string; title: string }[];
  selected: string[] | null;
  onChange: (next: string[] | null) => void;
  loading?: boolean;
  error?: boolean;
  onRetry?: () => void;
}) {
  const all = selected === null || (options.length > 0 && options.every((option) => selected.includes(option.code)));
  const partial = !all && Boolean(selected?.length);
  return (
    <fieldset className="work-type-filter" disabled={loading} aria-busy={loading}>
      <legend>
        <Tags size={16} aria-hidden="true" /> نوع تیکت
      </legend>
      <div className="work-type-filter-heading">
        <p>نوع‌های موردنظر را انتخاب کنید</p>
        <span>{selected === null ? "همه انواع" : `${selected.length.toLocaleString("fa-IR")} نوع انتخاب‌شده`}</span>
      </div>
      {loading ? (
        <p className="work-type-loading" role="status">
          در حال دریافت انواع تیکت…
        </p>
      ) : error ? (
        <div className="work-type-error" role="alert">
          انواع تیکت دریافت نشد.{" "}
          <button type="button" onClick={onRetry}>
            تلاش دوباره
          </button>
        </div>
      ) : (
        <div className="work-type-options">
          <label className={`work-type-option is-all${all ? " is-selected" : ""}`}>
            <input
              type="checkbox"
              checked={all}
              ref={(element) => {
                if (element) element.indeterminate = partial;
              }}
              onChange={(event) => onChange(event.target.checked ? null : [])}
            />
            <span>همه انواع</span>
          </label>
          {options.map((option) => {
            const checked = selected === null || selected.includes(option.code);
            return (
              <label key={option.code} className={`work-type-option${checked ? " is-selected" : ""}`}>
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => onChange(toggleTicketType(selected, option.code, options))}
                />
                <span>{option.title}</span>
              </label>
            );
          })}
          {!options.length && <p className="work-type-loading">نوع تیکتی تعریف نشده است.</p>}
        </div>
      )}
    </fieldset>
  );
}
