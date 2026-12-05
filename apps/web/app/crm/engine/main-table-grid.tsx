import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { SchemaDataGrid } from "@plane/ui";
import type { SchemaGridColumn } from "@plane/ui";

type Preferences = { columns: SchemaGridColumn[]; height: number; rowHeight: number };
export function readGridPreferences(value: unknown): Preferences {
  const data = value && typeof value === "object" ? (value as Partial<Preferences>) : {};
  return {
    columns: Array.isArray(data.columns)
      ? data.columns
          .filter((column) => column && typeof column.field === "string")
          .map((column) => ({
            field: column.field,
            title: "",
            width: Math.min(800, Math.max(80, Number(column.width) || 180)),
            pin: column.pin === "left" || column.pin === "right" ? column.pin : "",
          }))
      : [],
    height: Math.min(1000, Math.max(240, Number(data.height) || 640)),
    rowHeight: [48, 64, 88].includes(Number(data.rowHeight)) ? Number(data.rowHeight) : 64,
  };
}

export function MainTableGrid<T extends { id: string }>({
  storageKey,
  columns,
  rows,
  renderCell,
  onRowClick,
  rowClassName,
}: {
  storageKey: string;
  columns: SchemaGridColumn[];
  rows: T[];
  renderCell: (row: T, column: SchemaGridColumn) => ReactNode;
  onRowClick?: (row: T) => void;
  rowClassName?: (row: T) => string | undefined;
}) {
  const [preferences, setPreferences] = useState<Preferences>(() => {
    try {
      return readGridPreferences(JSON.parse(localStorage.getItem(storageKey) || "null"));
    } catch {
      return readGridPreferences(null);
    }
  });
  const update = (patch: Partial<Preferences>) => {
    const next = readGridPreferences({ ...preferences, ...patch });
    setPreferences(next);
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      /* Session-only in private browsing. */
    }
  };
  const arranged = useMemo(() => {
    const byId = new Map(columns.map((column) => [column.field, column]));
    const ordered = preferences.columns.flatMap((saved) => {
      const current = byId.get(saved.field);
      if (!current) return [];
      byId.delete(saved.field);
      return [{ ...current, width: saved.width, pin: saved.pin }];
    });
    return [...ordered, ...byId.values()];
  }, [columns, preferences.columns]);
  return (
    <div className="main-table-grid">
      <details className="main-table-preferences">
        <summary>اندازه و چیدمان جدول</summary>
        <div className="main-table-preference-controls">
          <label>
            ارتفاع جدول
            <input
              aria-label="ارتفاع جدول"
              type="range"
              min="240"
              max="1000"
              step="40"
              value={preferences.height}
              onChange={(event) => update({ height: Number(event.target.value) })}
            />
          </label>
          <label>
            فاصلهٔ ردیف‌ها
            <select
              aria-label="فاصلهٔ ردیف‌ها"
              value={preferences.rowHeight}
              onChange={(event) => update({ rowHeight: Number(event.target.value) })}
            >
              <option value="48">فشرده</option>
              <option value="64">معمولی</option>
              <option value="88">باز</option>
            </select>
          </label>
          <button type="button" onClick={() => update({ columns: [], height: 640, rowHeight: 64 })}>
            بازنشانی چیدمان
          </button>
        </div>
        <p>لبهٔ ستون را برای تغییر اندازه بکشید؛ عنوان ستون را برای جابه‌جایی بکشید. تنظیمات فقط برای شما ذخیره می‌شود.</p>
        <div className="main-table-column-settings">
          {arranged.map((column) => (
            <label key={column.field}>
              <span>{column.title}</span>
              <input
                aria-label={`عرض ${column.title}`}
                type="number"
                min="80"
                max="800"
                step="20"
                value={column.width}
                onChange={(event) =>
                  update({
                    columns: arranged.map((item) =>
                      item.field === column.field ? { ...item, width: Number(event.target.value) } : item
                    ),
                  })
                }
              />
              <select
                aria-label={`سنجاق ${column.title}`}
                value={column.pin || ""}
                onChange={(event) =>
                  update({
                    columns: arranged.map((item) =>
                      item.field === column.field
                        ? { ...item, pin: event.target.value as SchemaGridColumn["pin"] }
                        : item
                    ),
                  })
                }
              >
                <option value="">بدون سنجاق</option>
                <option value="right">راست</option>
                <option value="left">چپ</option>
              </select>
            </label>
          ))}
        </div>
      </details>
      <SchemaDataGrid
        columns={arranged}
        rows={rows}
        selected={[]}
        onSelect={() => {}}
        selectable={false}
        fillHeight={preferences.height !== 640}
        onColumnsChange={(next) => update({ columns: next })}
        renderCell={renderCell}
        height={preferences.height}
        rowHeight={preferences.rowHeight}
        rowClassName={rowClassName}
        onRowClick={onRowClick}
      />
    </div>
  );
}
