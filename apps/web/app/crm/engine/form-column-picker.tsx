export function FormColumnPicker({
  columns,
  onChange,
}: {
  columns?: 1 | 2 | 3;
  onChange: (columns: 1 | 2 | 3) => void;
}) {
  return (
    <div className="engine-studio-column-picker" role="group" aria-label="تعداد ستون‌های فرم">
      {([1, 2, 3] as const).map((count) => (
        <button key={count} type="button" aria-pressed={columns === count} onClick={() => onChange(count)}>
          <span className="engine-studio-column-icon" aria-hidden="true">
            {Array.from({ length: count }, (_, index) => (
              <i key={index} />
            ))}
          </span>
          <span>{count.toLocaleString("fa-IR")} ستونه</span>
        </button>
      ))}
    </div>
  );
}
