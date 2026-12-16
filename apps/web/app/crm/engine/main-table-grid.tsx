import { Fragment, useCallback, useContext, useId, useMemo, useRef, useState } from "react";
import type { CSSProperties, PointerEvent, ReactNode } from "react";
import { TableScroll } from "@plane/ui";
import { ChevronDown, ChevronLeft, GripHorizontal, GripVertical, SlidersHorizontal, X } from "lucide-react";
import { TableColumnFilter, TableColumnFilterContext, columnFilterField } from "./table-column-filter";
import type { SchemaGridColumn } from "@plane/ui";
import { csvDocument, displayedCellText, saveDownload } from "../csv";
import { errorMessage } from "../api";
import { SELECTION_COLUMN_WIDTH, selectTableRows, tableSelectionState } from "./table-selection";

export type GridExportOptions = {
  columns: { field: string; title: string }[];
  rowIds: string[];
  filters: Record<string, string[]>;
  sort: string;
  direction: "asc" | "desc";
  group: string;
};

type Preferences = { columns: SchemaGridColumn[]; height: number; rowHeight: number };
type Layout = Preferences & {
  manualHeight?: boolean;
  hidden: string[];
  sort: string;
  direction: "asc" | "desc";
  group: string;
  fontSize: number;
  striped: boolean;
  gridLines: boolean;
  alignment: "start" | "center";
};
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
export function readLayout(value: unknown): Layout {
  const data = value && typeof value === "object" ? (value as Partial<Layout>) : {};
  return {
    ...readGridPreferences(value),
    manualHeight: data.manualHeight === true,
    hidden: Array.isArray(data.hidden) ? data.hidden.filter((id) => typeof id === "string") : [],
    sort: typeof data.sort === "string" ? data.sort : "",
    direction: data.direction === "desc" ? "desc" : "asc",
    group: typeof data.group === "string" ? data.group : "",
    fontSize: [11, 13, 15].includes(Number(data.fontSize)) ? Number(data.fontSize) : 13,
    striped: data.striped === true,
    gridLines: data.gridLines === true,
    alignment: data.alignment === "center" ? "center" : "start",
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
  exportLoading = false,
  onExport,
  toolbar,
  headerHints,
  renderGroupLabel,
  selection,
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
  exportLoading?: boolean;
  onExport?: (options: GridExportOptions) => Promise<void>;
  toolbar?: ReactNode;
  headerHints?: Record<string, ReactNode>;
  renderGroupLabel?: (row: T, field: string) => ReactNode;
  selection?: {
    ids: string[];
    onChange: (ids: string[]) => void;
    disabled?: boolean;
    limit?: number;
    label?: (id: string) => string;
  };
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
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const settingsId = useId();
  const [columnSearch, setColumnSearch] = useState("");
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(new Set());
  const search = "";
  const selectedIds = new Set(selection?.ids || []);
  const [columnFilters, setColumnFilters] = useState<Record<string, string[]>>({});
  const filterContext = useContext(TableColumnFilterContext);
  const [dragging, setDragging] = useState("");
  const table = useRef<HTMLTableElement>(null);
  const update = (patch: Partial<Layout>) => {
    const next = readLayout({ ...preferences, ...patch });
    setPreferences(next);
    persist(storageKey, next);
  };
  const arranged = useMemo<SchemaGridColumn[]>(() => {
    const byId = new Map(columns.map((column) => [column.field, column]));
    const result = preferences.columns.flatMap((savedColumn) => {
      const current = byId.get(savedColumn.field);
      if (!current) return [];
      byId.delete(savedColumn.field);
      return [{ ...current, width: savedColumn.width, pin: "" as const }];
    });
    return [...result, ...byId.values()].map((column) =>
      Object.assign({}, column, {
        pin: column.field === "native:عملیات" ? ("left" as const) : ("" as const),
      })
    );
  }, [columns, preferences.columns]);
  const selectedColumns = arranged.filter((column) => !preferences.hidden.includes(column.field));
  const visible = selectedColumns.length ? selectedColumns : arranged.slice(0, 1);
  const ordered = [
    ...visible.filter((column) => column.pin === "right"),
    ...visible.filter((column) => !column.pin),
    ...visible.filter((column) => column.pin === "left"),
  ];
  const getText = useCallback((row: T, field: string) => cellText?.(row, field) || "", [cellText]);
  const filtered = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    const result = rows.filter(
      (row) =>
        (!query || columns.some((column) => getText(row, column.field).toLocaleLowerCase().includes(query))) &&
        Object.entries(columnFilters).every(([field, values]) => !values.length || values.includes(getText(row, field)))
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
  }, [rows, columns, search, preferences.sort, preferences.group, preferences.direction, getText, columnFilters]);
  const pageIds = filtered.map((row) => row.id);
  const pageSelection = tableSelectionState(selection?.ids || [], pageIds, selection?.limit);
  const groupCounts = useMemo(() => {
    const counts = new Map<string, number>();
    if (preferences.group)
      for (const row of filtered) {
        const key = getText(row, preferences.group) || "بدون مقدار";
        counts.set(key, (counts.get(key) || 0) + 1);
      }
    return counts;
  }, [filtered, preferences.group, getText]);
  const moveColumn = (from: string, to: string, after = false) => {
    const item = arranged.find((column) => column.field === from);
    if (!item || from === to || from === "native:عملیات") return;
    const next = arranged.filter((column) => column.field !== from);
    next.splice(next.findIndex((column) => column.field === to) + (after && to !== "native:عملیات" ? 1 : 0), 0, item);
    update({ columns: next });
  };
  const resize = (event: PointerEvent<HTMLButtonElement>, column: SchemaGridColumn) => {
    event.preventDefault();
    event.stopPropagation();
    const start = event.clientX;
    let width = column.width;
    const elements = table.current?.querySelectorAll<HTMLElement>("[data-column]");
    const apply = () => {
      elements?.forEach((element) => {
        if (element.dataset.column === column.field) element.style.width = `${width}px`;
      });
      if (table.current)
        table.current.style.width = `${ordered.reduce((total, item) => total + item.width, selection ? SELECTION_COLUMN_WIDTH : 0) + width - column.width}px`;
    };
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
      {Object.values(filterContext?.selected || columnFilters).some((values) => values.length > 0) && (
        <button
          type="button"
          className="main-table-clear-filters"
          onClick={() => {
            if (filterContext)
              for (const field of Object.keys(filterContext.selected)) filterContext.onChange(field, []);
            else setColumnFilters({});
          }}
        >
          پاک کردن فیلتر ستون‌ها
        </button>
      )}
      <div className="main-table-topbar">
        {toolbar}
        <button
          type="button"
          className="main-table-settings-button"
          aria-expanded={settingsOpen}
          aria-controls={settingsId}
          onClick={() => setSettingsOpen((previous) => !previous)}
        >
          <SlidersHorizontal size={15} />
          تنظیم جدول
        </button>
        {settingsOpen && (
          <div
            id={settingsId}
            className="main-table-preferences main-table-simple-panel"
            role="region"
            aria-label="تنظیمات جدول"
          >
            <fieldset className="main-table-settings-section">
              <legend>نمایش جدول</legend>
              <div className="main-table-settings-fields">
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
                <label>
                  اندازهٔ متن
                  <select
                    aria-label="اندازهٔ متن جدول"
                    value={preferences.fontSize}
                    onChange={(event) => update({ fontSize: Number(event.target.value) })}
                  >
                    <option value="11">کوچک</option>
                    <option value="13">معمولی</option>
                    <option value="15">بزرگ</option>
                  </select>
                </label>
                <label>
                  تراز محتوا
                  <select
                    aria-label="تراز محتوای جدول"
                    value={preferences.alignment}
                    onChange={(event) => update({ alignment: event.target.value === "center" ? "center" : "start" })}
                  >
                    <option value="start">راست‌چین</option>
                    <option value="center">وسط‌چین</option>
                  </select>
                </label>
              </div>
              <div className="main-table-settings-toggles">
                <label>
                  <input
                    type="checkbox"
                    checked={preferences.striped}
                    onChange={(event) => update({ striped: event.target.checked })}
                  />
                  رنگ‌بندی یک‌درمیان ردیف‌ها
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={preferences.gridLines}
                    onChange={(event) => update({ gridLines: event.target.checked })}
                  />
                  خطوط بین ستون‌ها
                </label>
              </div>
            </fieldset>
            <fieldset className="main-table-settings-section">
              <legend>اندازه و چیدمان</legend>
              <div className="main-table-preference-controls">
                <button
                  type="button"
                  onClick={() => {
                    const available = table.current?.closest<HTMLElement>(".main-table-scroll")?.clientWidth;
                    if (!available || !ordered.length) return;
                    const actionsWidth = ordered.find((column) => column.field === "native:عملیات")?.width || 0;
                    const width = Math.min(
                      800,
                      Math.max(
                        100,
                        Math.floor((available - actionsWidth) / Math.max(1, ordered.length - (actionsWidth ? 1 : 0)))
                      )
                    );
                    update({
                      columns: arranged.map((column) =>
                        ordered.includes(column) && column.field !== "native:عملیات" ? { ...column, width } : column
                      ),
                    });
                  }}
                >
                  متناسب با عرض صفحه
                </button>
                <button
                  type="button"
                  onClick={() =>
                    update({
                      columns: arranged.map((column) => ({
                        ...column,
                        width: columns.find((original) => original.field === column.field)?.width || 180,
                      })),
                      height: 640,
                      manualHeight: false,
                    })
                  }
                >
                  بازنشانی اندازه‌ها
                </button>
                <button type="button" onClick={() => update({ height: 640, manualHeight: false })}>
                  ارتفاع خودکار
                </button>
                <button
                  type="button"
                  onClick={() =>
                    update({
                      columns: [],
                      hidden: [],
                      height: 640,
                      rowHeight: 64,
                      manualHeight: false,
                      sort: "",
                      group: "",
                      fontSize: 13,
                      striped: false,
                      gridLines: false,
                      alignment: "start",
                    })
                  }
                >
                  بازنشانی همهٔ تنظیمات
                </button>
              </div>
              <p>ستون‌ها را از دستگیرهٔ کنار عنوان بکشید؛ عرض را از لبهٔ ستون و ارتفاع را از پایین جدول تغییر دهید.</p>
            </fieldset>
            <fieldset className="main-table-settings-section">
              <legend>ستون‌های قابل نمایش</legend>
              <div className="main-table-preference-controls">
                <input
                  aria-label="جستجو در ستون‌های جدول"
                  placeholder="جستجوی ستون…"
                  value={columnSearch}
                  onChange={(event) => setColumnSearch(event.target.value)}
                />
                <button type="button" onClick={() => update({ hidden: [] })}>
                  نمایش همهٔ ستون‌ها
                </button>
              </div>
              <div className="main-table-visible-columns">
                {arranged
                  .filter((column) =>
                    column.title.toLocaleLowerCase().includes(columnSearch.trim().toLocaleLowerCase())
                  )
                  .map((column) => (
                    <label key={column.field}>
                      <input
                        type="checkbox"
                        aria-label={`نمایش ${column.title}`}
                        checked={visible.some((item) => item.field === column.field)}
                        disabled={visible.length === 1 && visible[0].field === column.field}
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
                  ))}
              </div>
            </fieldset>
            <details className="main-table-settings-section main-table-group-settings">
              <summary>گروه‌بندی ردیف‌های این صفحه</summary>
              <label>
                گروه‌بندی بر اساس
                <select
                  aria-label="گروه‌بندی ردیف‌های این صفحه"
                  value={preferences.group}
                  onChange={(event) => {
                    setCollapsedGroups(new Set());
                    update({ group: event.target.value });
                  }}
                >
                  <option value="">بدون گروه‌بندی</option>
                  {arranged
                    .filter((column) => column.field !== "native:عملیات")
                    .map((column) => (
                      <option key={column.field} value={column.field}>
                        {column.title}
                      </option>
                    ))}
                </select>
              </label>
              {preferences.group && (
                <div className="main-table-preference-controls">
                  <button type="button" onClick={() => setCollapsedGroups(new Set())}>
                    بازکردن گروه‌ها
                  </button>
                  <button type="button" onClick={() => setCollapsedGroups(new Set(groupCounts.keys()))}>
                    بستن گروه‌ها
                  </button>
                </div>
              )}
            </details>
            <details className="main-table-layouts">
              <summary>چیدمان‌های ذخیره‌شده</summary>
              <div className="main-table-preference-controls">
                <input
                  aria-label="نام چیدمان"
                  placeholder="نام چیدمان"
                  maxLength={80}
                  value={layoutName}
                  onChange={(event) => setLayoutName(event.target.value)}
                />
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
                      <X size={14} aria-hidden />
                    </button>
                  </span>
                ))}
              </div>
            </details>
            {allowExport && (
              <button
                type="button"
                disabled={exportLoading || exporting}
                onClick={async () => {
                  const exportColumns = ordered.filter((column) => column.field !== "native:عملیات");
                  if (onExport) {
                    setExporting(true);
                    setExportError("");
                    try {
                      await onExport({
                        columns: exportColumns.map(({ field, title }) => ({ field, title })),
                        rowIds: filtered.map((row) => row.id),
                        filters: columnFilters,
                        sort: preferences.sort,
                        direction: preferences.direction,
                        group: preferences.group,
                      });
                    } catch (error) {
                      setExportError(errorMessage(error, "دریافت خروجی CSV انجام نشد؛ دوباره تلاش کنید."));
                    } finally {
                      setExporting(false);
                    }
                    return;
                  }
                  const displayed = new Map<string, Map<string, string>>();
                  table.current?.querySelectorAll<HTMLTableRowElement>("tbody tr[data-entry-key]").forEach((row) => {
                    const cells = new Map<string, string>();
                    row
                      .querySelectorAll<HTMLTableCellElement>("td[data-column]")
                      .forEach((cell) => cells.set(cell.dataset.column || "", displayedCellText(cell)));
                    displayed.set(row.dataset.entryKey || "", cells);
                  });
                  const data = csvDocument([
                    exportColumns.map((column) => column.title),
                    ...filtered.map((row) =>
                      exportColumns.map(
                        (column) => displayed.get(row.id)?.get(column.field) ?? getText(row, column.field)
                      )
                    ),
                  ]);
                  saveDownload(new Blob([data], { type: "text/csv;charset=utf-8" }), "table.csv");
                }}
              >
                {exporting ? "در حال آماده‌سازی خروجی…" : onExport ? "خروجی CSV جدول" : "خروجی CSV این صفحه"}
              </button>
            )}
            {exportError && (
              <p role="alert" className="ticket-error-text">
                {exportError}
              </p>
            )}
            <p className="main-table-settings-note">تنظیمات برای حساب شما در این مرورگر ذخیره می‌شود.</p>
          </div>
        )}
      </div>
      <TableScroll
        className="main-table-scroll"
        style={
          {
            maxHeight: preferences.manualHeight ? `${preferences.height}px` : `min(${preferences.height}px, 75dvh)`,
            height: preferences.manualHeight ? `${preferences.height}px` : undefined,
            "--main-row-height": `${preferences.rowHeight}px`,
          } as CSSProperties
        }
      >
        <table
          ref={table}
          className={`${tableClassName || ""} main-native-table${preferences.striped ? " main-table-striped" : ""}${preferences.gridLines ? " main-table-grid-lines" : ""}`}
          data-alignment={preferences.alignment}
          style={
            {
              width: ordered.reduce((total, column) => total + column.width, selection ? SELECTION_COLUMN_WIDTH : 0),
              minWidth: "100%",
              tableLayout: "fixed",
              "--main-table-font-size": `${preferences.fontSize}px`,
            } as CSSProperties
          }
        >
          <colgroup>
            {selection && <col style={{ width: SELECTION_COLUMN_WIDTH }} />}
            {ordered.map((column) => (
              <col key={column.field} data-column={column.field} style={{ width: column.width }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {selection && (
                <th scope="col" className="main-table-selection" style={{ width: SELECTION_COLUMN_WIDTH }}>
                  <label
                    className="main-table-selection-label"
                    title={
                      selection.limit
                        ? `حداکثر ${selection.limit.toLocaleString("fa-IR")} مورد در هر عملیات`
                        : "انتخاب ردیف‌های این صفحه"
                    }
                  >
                    <input
                      type="checkbox"
                      aria-label={
                        selection.limit
                          ? `انتخاب تا ${selection.limit.toLocaleString("fa-IR")} ردیف این صفحه`
                          : "انتخاب ردیف‌های این صفحه"
                      }
                      disabled={selection.disabled || !filtered.length}
                      checked={pageSelection.checked}
                      aria-checked={pageSelection.mixed ? "mixed" : pageSelection.checked}
                      ref={(input) => {
                        if (input) input.indeterminate = pageSelection.mixed;
                      }}
                      onChange={(event) =>
                        selection.onChange(
                          selectTableRows(selection.ids, pageIds, event.target.checked, selection.limit)
                        )
                      }
                    />
                    <span>انتخاب</span>
                  </label>
                </th>
              )}
              {ordered.map((column) => (
                <th
                  key={column.field}
                  scope="col"
                  data-column={column.field}
                  onDragOver={(event) => {
                    if (dragging) {
                      event.preventDefault();
                      event.currentTarget.dataset.dragOver = "true";
                    }
                  }}
                  onDragLeave={(event) => {
                    delete event.currentTarget.dataset.dragOver;
                  }}
                  onDrop={(event) => {
                    event.preventDefault();
                    delete event.currentTarget.dataset.dragOver;
                    moveColumn(
                      dragging || event.dataTransfer.getData("text/plain"),
                      column.field,
                      event.clientX <=
                        event.currentTarget.getBoundingClientRect().left +
                          event.currentTarget.getBoundingClientRect().width / 2
                    );
                    setDragging("");
                  }}
                  onDragEnd={() => setDragging("")}
                  style={{ width: column.width, ...pin(column) }}
                >
                  <div className="main-table-heading-row">
                    {column.field !== "native:عملیات" && (
                      <button
                        type="button"
                        className="main-table-drag-handle"
                        draggable
                        aria-label={`جابجایی ستون ${column.title}`}
                        onDragStart={(event) => {
                          setDragging(column.field);
                          event.dataTransfer.setData("text/plain", column.field);
                          event.dataTransfer.effectAllowed = "move";
                        }}
                      >
                        <GripVertical size={13} />
                      </button>
                    )}
                    {column.field === "native:عملیات" ? (
                      column.title
                    ) : (
                      <TableColumnFilter
                        field={column.field}
                        title={column.title}
                        options={
                          filterContext && columnFilterField(column.field)
                            ? []
                            : [...new Set(rows.map((row) => getText(row, column.field)))].map((value) => ({
                                id: value,
                                label: value || "بدون مقدار",
                              }))
                        }
                        selected={
                          filterContext && columnFilterField(column.field)!
                            ? filterContext.selected[columnFilterField(column.field)!] || []
                            : columnFilters[column.field] || []
                        }
                        onApply={(values) => {
                          if (filterContext && columnFilterField(column.field)!)
                            filterContext.onChange(columnFilterField(column.field)!, values);
                          else setColumnFilters({ ...columnFilters, [column.field]: values });
                        }}
                        onSort={(direction) => update({ sort: column.field, direction })}
                      />
                    )}
                    {headerHints?.[column.field]}
                  </div>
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
                      <td colSpan={ordered.length + (selection ? 1 : 0)}>
                        <button
                          type="button"
                          className="main-table-group-toggle"
                          aria-expanded={!collapsedGroups.has(group)}
                          onClick={() =>
                            setCollapsedGroups((previous) => {
                              const next = new Set(previous);
                              if (next.has(group)) next.delete(group);
                              else next.add(group);
                              return next;
                            })
                          }
                        >
                          {collapsedGroups.has(group) ? <ChevronLeft size={15} /> : <ChevronDown size={15} />}
                          <span>{renderGroupLabel ? renderGroupLabel(row, preferences.group) : group}</span>
                          <small>{(groupCounts.get(group) || 0).toLocaleString("fa-IR")} مورد</small>
                        </button>
                      </td>
                    </tr>
                  )}
                  <tr
                    hidden={Boolean(group && collapsedGroups.has(group))}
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
                    {selection && (
                      <td className="main-table-selection" style={{ width: SELECTION_COLUMN_WIDTH }}>
                        <input
                          type="checkbox"
                          aria-label={`انتخاب ${selection.label?.(row.id) || "ردیف"}`}
                          disabled={
                            selection.disabled ||
                            (!selectedIds.has(row.id) && selectedIds.size >= (selection.limit ?? Infinity))
                          }
                          checked={selectedIds.has(row.id)}
                          onChange={(event) =>
                            selection.onChange(
                              selectTableRows(selection.ids, [row.id], event.target.checked, selection.limit)
                            )
                          }
                        />
                      </td>
                    )}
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
      <button
        type="button"
        className="main-table-height-resizer"
        aria-label="تغییر ارتفاع جدول"
        onPointerDown={(event) => {
          event.preventDefault();
          const start = event.clientY;
          const scroll = table.current?.closest<HTMLElement>(".main-table-scroll");
          if (!scroll) return;
          const initial = scroll.getBoundingClientRect().height;
          let height = initial;
          const move = (next: globalThis.PointerEvent) => {
            height = Math.min(1000, Math.max(240, initial + next.clientY - start));
            scroll.style.height = `${height}px`;
            scroll.style.maxHeight = `${height}px`;
          };
          const done = () => {
            document.removeEventListener("pointermove", move);
            document.removeEventListener("pointerup", done);
            document.removeEventListener("pointercancel", done);
            update({ height, manualHeight: true });
          };
          document.addEventListener("pointermove", move);
          document.addEventListener("pointerup", done, { once: true });
          document.addEventListener("pointercancel", done, { once: true });
        }}
        onKeyDown={(event) => {
          if (["ArrowUp", "ArrowDown"].includes(event.key)) {
            event.preventDefault();
            update({
              height: Math.min(1000, Math.max(240, preferences.height + (event.key === "ArrowDown" ? 40 : -40))),
              manualHeight: true,
            });
          }
        }}
      >
        <GripHorizontal size={18} />
      </button>
      {!filtered.length && (
        <p className="main-table-empty">با این فیلترها کاری پیدا نشد؛ فیلتر ستون را تغییر دهید یا پاک کنید.</p>
      )}
    </div>
  );
}
