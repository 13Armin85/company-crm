import { Fragment, useCallback, useMemo, useRef, useState } from "react";
import type { CSSProperties, PointerEvent, ReactNode } from "react";
import { TableScroll } from "@plane/ui";
import type { SchemaGridColumn } from "@plane/ui";

type Preferences = { columns: SchemaGridColumn[]; height: number; rowHeight: number };
type Layout = Preferences & { hidden: string[]; sort: string; direction: "asc" | "desc"; group: string };
type SavedLayout = { name: string; layout: Layout };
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
function readLayout(value: unknown): Layout {
  const data = value && typeof value === "object" ? (value as Partial<Layout>) : {};
  return {
    ...readGridPreferences(value),
    hidden: Array.isArray(data.hidden) ? data.hidden.filter((id) => typeof id === "string") : [],
    sort: typeof data.sort === "string" ? data.sort : "",
    direction: data.direction === "desc" ? "desc" : "asc",
    group: typeof data.group === "string" ? data.group : "",
  };
}
function stored<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) || "null") ?? fallback;
  } catch {
    return fallback;
  }
}
function persist(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Session-only in private browsing. */
  }
}
const csv = (text: string) => `"${(/^[=+@\-\t\r]/.test(text) ? "'" + text : text).replaceAll('"', '""')}"`;
export function MainTableGrid<T extends { id: string }>({
  storageKey,
  columns,
  rows,
  renderCell,
  onRowClick,
  rowClassName,
  tableClassName,
  cellClassName,
  cellText,
  allowExport = false,
}: {
  storageKey: string;
  columns: SchemaGridColumn[];
  rows: T[];
  renderCell: (row: T, column: SchemaGridColumn) => ReactNode;
  onRowClick?: (row: T) => void;
  rowClassName?: (row: T) => string | undefined;
  tableClassName?: string;
  cellClassName?: (row: T, field: string) => string | undefined;
  cellText?: (row: T, field: string) => string;
  allowExport?: boolean;
}) {
  const [preferences, setPreferences] = useState<Layout>(() => readLayout(stored(storageKey, null)));
  const [saved, setSaved] = useState<SavedLayout[]>(() => {
    const data = stored<unknown>(storageKey + ":layouts", []);
    return Array.isArray(data)
      ? data
          .filter((row) => row && typeof row.name === "string")
          .map((row) => ({ name: row.name, layout: readLayout(row.layout) }))
      : [];
  });
  const [layoutName, setLayoutName] = useState("");
  const [search, setSearch] = useState("");
  const [dragging, setDragging] = useState("");
  const table = useRef<HTMLTableElement>(null);
  const update = (patch: Partial<Layout>) => {
    const next = readLayout({ ...preferences, ...patch });
    setPreferences(next);
    persist(storageKey, next);
  };
  const arranged = useMemo(() => {
    const byId = new Map(columns.map((column) => [column.field, column]));
    const result = preferences.columns.flatMap((savedColumn) => {
      const current = byId.get(savedColumn.field);
      if (!current) return [];
      byId.delete(savedColumn.field);
      return [{ ...current, width: savedColumn.width, pin: savedColumn.pin }];
    });
    return [...result, ...byId.values()];
  }, [columns, preferences.columns]);
  const visible = arranged.filter(
    (column) => !preferences.hidden.includes(column.field) || column.field === "native:عملیات"
  );
  const ordered = [
    ...visible.filter((column) => column.pin === "right"),
    ...visible.filter((column) => !column.pin),
    ...visible.filter((column) => column.pin === "left"),
  ];
  const getText = useCallback((row: T, field: string) => cellText?.(row, field) || "", [cellText]);
  const filtered = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    const result = rows.filter(
      (row) => !query || columns.some((column) => getText(row, column.field).toLocaleLowerCase().includes(query))
    );
    if (preferences.sort || preferences.group) {
      // oxlint-disable-next-line unicorn/no-array-sort -- A private page projection; support ES2022 browsers.
      result.sort((left, right) => {
        const group = preferences.group
          ? getText(left, preferences.group).localeCompare(getText(right, preferences.group), "fa", { numeric: true })
          : 0;
        return (
          group ||
          (preferences.sort
            ? getText(left, preferences.sort).localeCompare(getText(right, preferences.sort), "fa", { numeric: true }) *
              (preferences.direction === "desc" ? -1 : 1)
            : 0)
        );
      });
    }
    return result;
  }, [rows, columns, search, preferences.sort, preferences.group, preferences.direction, getText]);
  const moveColumn = (from: string, to: string) => {
    const item = arranged.find((column) => column.field === from);
    if (!item || from === to) return;
    const next = arranged.filter((column) => column.field !== from);
    next.splice(
      next.findIndex((column) => column.field === to),
      0,
      item
    );
    update({ columns: next });
  };
  const resize = (event: PointerEvent<HTMLButtonElement>, column: SchemaGridColumn) => {
    event.preventDefault();
    event.stopPropagation();
    const start = event.clientX;
    let width = column.width;
    const elements = table.current?.querySelectorAll<HTMLElement>("[data-column]");
    const apply = () =>
      elements?.forEach((element) => {
        if (element.dataset.column === column.field) element.style.width = `${width}px`;
      });
    const move = (next: globalThis.PointerEvent) => {
      width = Math.min(800, Math.max(80, column.width + start - next.clientX));
      apply();
    };
    const done = () => {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", done);
      document.removeEventListener("pointercancel", done);
      update({ columns: arranged.map((item) => (item.field === column.field ? { ...item, width } : item)) });
    };
    document.addEventListener("pointermove", move);
    document.addEventListener("pointerup", done, { once: true });
    document.addEventListener("pointercancel", done, { once: true });
  };
  const pin = (column: SchemaGridColumn): CSSProperties => {
    if (!column.pin) return {};
    const peers = ordered.filter((item) => item.pin === column.pin);
    const index = peers.indexOf(column);
    const previous = column.pin === "right" ? peers.slice(0, index) : peers.slice(index + 1);
    return {
      position: "sticky",
      [column.pin]: previous.reduce((total, item) => total + item.width, 0),
      zIndex: 2,
      background: "var(--surface)",
    };
  };
  return (
    <div className="main-table-grid">
      <details className="main-table-preferences">
        <summary>تنظیمات و شخصی‌سازی جدول</summary>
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
          <button
            type="button"
            onClick={() => update({ columns: [], height: 640, rowHeight: 64, hidden: [], sort: "", group: "" })}
          >
            بازنشانی چیدمان
          </button>
        </div>
        <div className="main-table-preference-controls">
          <label>
            جستجو در این صفحه
            <input aria-label="جستجو در این صفحه" value={search} onChange={(event) => setSearch(event.target.value)} />
          </label>
          {allowExport && (
            <button
              type="button"
              onClick={() => {
                const exportColumns = ordered.filter((column) => column.field !== "native:عملیات");
                const data = [
                  exportColumns.map((column) => csv(column.title)).join(","),
                  ...filtered.map((row) => exportColumns.map((column) => csv(getText(row, column.field))).join(",")),
                ].join("\r\n");
                const url = URL.createObjectURL(new Blob(["\ufeff", data], { type: "text/csv;charset=utf-8" }));
                const link = document.createElement("a");
                link.href = url;
                link.download = "table.csv";
                link.click();
                setTimeout(() => URL.revokeObjectURL(url), 1000);
              }}
            >
              خروجی CSV این صفحه
            </button>
          )}
          <label>
            مرتب‌سازی این صفحه
            <select
              aria-label="مرتب‌سازی این صفحه"
              value={preferences.sort}
              onChange={(event) => update({ sort: event.target.value })}
            >
              <option value="">ترتیب پیش‌فرض</option>
              {columns
                .filter((column) => column.field !== "native:عملیات")
                .map((column) => (
                  <option key={column.field} value={column.field}>
                    {column.title}
                  </option>
                ))}
            </select>
          </label>
          <select
            aria-label="جهت مرتب‌سازی"
            value={preferences.direction}
            onChange={(event) => update({ direction: event.target.value as Layout["direction"] })}
          >
            <option value="asc">صعودی</option>
            <option value="desc">نزولی</option>
          </select>
          <label>
            گروه‌بندی این صفحه
            <select
              aria-label="گروه‌بندی این صفحه"
              value={preferences.group}
              onChange={(event) => update({ group: event.target.value })}
            >
              <option value="">بدون گروه‌بندی</option>
              {columns
                .filter((column) => column.field !== "native:عملیات")
                .map((column) => (
                  <option key={column.field} value={column.field}>
                    {column.title}
                  </option>
                ))}
            </select>
          </label>
        </div>
        <div className="main-table-preference-controls">
          <label>
            نام چیدمان
            <input
              aria-label="نام چیدمان"
              maxLength={80}
              value={layoutName}
              onChange={(event) => setLayoutName(event.target.value)}
            />
          </label>
          <button
            type="button"
            disabled={!layoutName.trim()}
            onClick={() => {
              const next = [
                ...saved.filter((item) => item.name !== layoutName.trim()),
                { name: layoutName.trim(), layout: preferences },
              ].slice(-20);
              setSaved(next);
              persist(storageKey + ":layouts", next);
              setLayoutName("");
            }}
          >
            ذخیرهٔ چیدمان
          </button>
          {saved.map((item) => (
            <span className="main-table-saved-layout" key={item.name}>
              <button type="button" onClick={() => update(item.layout)}>
                {item.name}
              </button>
              <button
                type="button"
                aria-label={`حذف چیدمان ${item.name}`}
                onClick={() => {
                  const next = saved.filter((layout) => layout.name !== item.name);
                  setSaved(next);
                  persist(storageKey + ":layouts", next);
                }}
              >
                ×
              </button>
            </span>
          ))}
        </div>
        <p>
          نمایش، عرض، ترتیب و سنجاق ستون‌ها را تنظیم کنید. جستجو، مرتب‌سازی و گروه‌بندی این بخش روی ردیف‌های همین صفحه اعمال
          می‌شود.
        </p>
        <div className="main-table-column-settings">
          {arranged.map((column, index) => (
            <div className="main-table-column-setting" key={column.field}>
              <label>
                <input
                  aria-label={`نمایش ${column.title}`}
                  type="checkbox"
                  checked={!preferences.hidden.includes(column.field)}
                  disabled={
                    column.field === "native:عملیات" ||
                    (visible.length === 1 && !preferences.hidden.includes(column.field))
                  }
                  onChange={(event) =>
                    update({
                      hidden: event.target.checked
                        ? preferences.hidden.filter((field) => field !== column.field)
                        : [...preferences.hidden, column.field],
                    })
                  }
                />
                {column.title}
              </label>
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
              <button
                type="button"
                aria-label={`انتقال ${column.title} به بالا`}
                disabled={index === 0}
                onClick={() => moveColumn(column.field, arranged[index - 1].field)}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`انتقال ${column.title} به پایین`}
                disabled={index === arranged.length - 1}
                onClick={() => {
                  const next = [...arranged];
                  [next[index], next[index + 1]] = [next[index + 1], next[index]];
                  update({ columns: next });
                }}
              >
                ↓
              </button>
            </div>
          ))}
        </div>
      </details>
      <TableScroll
        className="main-table-scroll"
        style={
          {
            maxHeight: `min(${preferences.height}px, 75dvh)`,
            "--main-row-height": `${preferences.rowHeight}px`,
          } as CSSProperties
        }
      >
        <table
          ref={table}
          className={`${tableClassName || ""} main-native-table`}
          style={{
            width: ordered.reduce((total, column) => total + column.width, 0),
            minWidth: "100%",
            tableLayout: "fixed",
          }}
        >
          <colgroup>
            {ordered.map((column) => (
              <col key={column.field} data-column={column.field} style={{ width: column.width }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {ordered.map((column) => (
                <th
                  key={column.field}
                  scope="col"
                  data-column={column.field}
                  style={{ width: column.width, ...pin(column) }}
                >
                  <span
                    draggable
                    onDragStart={() => setDragging(column.field)}
                    onDragOver={(event) => event.preventDefault()}
                    onDrop={(event) => {
                      event.preventDefault();
                      moveColumn(dragging, column.field);
                      setDragging("");
                    }}
                    className="main-table-heading"
                  >
                    {column.title}
                  </span>
                  <button
                    type="button"
                    className="main-table-resizer"
                    aria-label={`تغییر عرض ${column.title}`}
                    onPointerDown={(event) => resize(event, column)}
                    onKeyDown={(event) => {
                      if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
                        event.preventDefault();
                        update({
                          columns: arranged.map((item) =>
                            item.field === column.field
                              ? Object.assign({}, item, {
                                  width: Math.max(
                                    80,
                                    Math.min(800, item.width + (event.key === "ArrowLeft" ? 20 : -20))
                                  ),
                                })
                              : item
                          ),
                        });
                      }
                    }}
                  >
                    ⋮
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map((row, index) => {
              const group = preferences.group ? getText(row, preferences.group) || "بدون مقدار" : "";
              const showGroup =
                group &&
                (index === 0 || getText(filtered[index - 1], preferences.group) !== getText(row, preferences.group));
              return (
                <Fragment key={row.id}>
                  {showGroup && (
                    <tr className="main-table-group">
                      <td colSpan={ordered.length}>{group}</td>
                    </tr>
                  )}
                  <tr
                    className={rowClassName?.(row)}
                    data-entry-key={row.id}
                    tabIndex={onRowClick ? 0 : undefined}
                    onClick={(event) => {
                      if (
                        !(event.target as HTMLElement).closest(
                          "a,button,input,select,textarea,[role='button'],[role='menuitem'],[role='combobox']"
                        )
                      )
                        onRowClick?.(row);
                    }}
                    onKeyDown={(event) => {
                      if (event.target === event.currentTarget && ["Enter", " "].includes(event.key)) {
                        event.preventDefault();
                        onRowClick?.(row);
                      }
                    }}
                  >
                    {ordered.map((column) => (
                      <td
                        data-column={column.field}
                        key={column.field}
                        className={cellClassName?.(row, column.field)}
                        style={{ width: column.width, ...pin(column) }}
                      >
                        <div className="main-table-cell-content">{renderCell(row, column)}</div>
                      </td>
                    ))}
                  </tr>
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </TableScroll>
      {!filtered.length && search && <p className="main-table-empty">در این صفحه نتیجه‌ای پیدا نشد.</p>}
    </div>
  );
}
