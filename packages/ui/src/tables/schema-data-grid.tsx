import { DataGrid, GridGap } from "./data-grid/data-grid";
import { useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";

export interface SchemaGridColumn {
  field: string;
  title: string;
  width: number;
  pin?: "right" | "left" | "";
}
export interface SchemaDataGridProps<T extends { id: string }> {
  columns: SchemaGridColumn[];
  rows: T[];
  selected: string[];
  onSelect: (ids: string[]) => void;
  onColumnsChange: (columns: SchemaGridColumn[]) => void;
  renderCell: (row: T, column: SchemaGridColumn) => ReactNode;
  rowStyle?: (row: T) => CSSProperties;
  cellStyle?: (row: T, column: SchemaGridColumn) => CSSProperties;
  groupKey?: (row: T) => string;
  groupLabel?: (key: string) => ReactNode;
  renderFooter?: (column: SchemaGridColumn) => ReactNode;
  height?: number;
  onRowClick?: (row: T) => void;
  selectable?: boolean;
  rowHeight?: number;
  rowClassName?: (row: T) => string | undefined;
  fillHeight?: boolean;
}

/** Virtual DOM rows complement server pagination; they never replace it. */
export function SchemaDataGrid<T extends { id: string }>({
  columns,
  rows,
  selected,
  onSelect,
  onColumnsChange,
  renderCell,
  rowStyle,
  cellStyle,
  groupKey,
  groupLabel,
  renderFooter,
  onRowClick,
  height = 640,
  selectable = true,
  rowHeight = 64,
  rowClassName,
  fillHeight = false,
}: SchemaDataGridProps<T>) {
  const [drag, setDrag] = useState("");
  const [resizing, setResizing] = useState<Record<string, number>>({});
  const container = useRef<HTMLDivElement>(null);
  const stopResize = useRef<(() => void) | null>(null);
  useEffect(() => () => stopResize.current?.(), []);
  const [containerWidth, setContainerWidth] = useState(0);

  const rowIdentity = rows.map((row) => row.id).join(",");
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const observer = new ResizeObserver(() => {
      setContainerWidth(element.clientWidth);
    });
    observer.observe(element);
    setContainerWidth(element.clientWidth);
    return () => observer.disconnect();
  }, []);
  const ordered = [
    ...columns.filter((c) => c.pin === "right"),
    ...columns.filter((c) => !c.pin),
    ...columns.filter((c) => c.pin === "left"),
  ];
  const minimumWidth = (column: SchemaGridColumn) => resizing[column.field] || column.width;
  const totalWidth = ordered.reduce((total, column) => total + minimumWidth(column), 0);
  // Expand the actual tracks as well as the table, so cells and sticky offsets
  // agree when a desktop has more space than the saved minimum widths.
  const selectionWidth = selectable ? 44 : 0;
  const scale = totalWidth ? Math.max(1, (containerWidth - selectionWidth) / totalWidth) : 1;
  const width = (column: SchemaGridColumn) => minimumWidth(column) * scale;
  const pinnedWidth = ordered.filter((column) => column.pin).reduce((total, column) => total + width(column), 0);
  const pinsSuspended =
    containerWidth > 0 &&
    columns.length > 1 &&
    pinnedWidth + selectionWidth > containerWidth - Math.min(160, containerWidth * 0.4);
  const overflowing = containerWidth > 0 && totalWidth + selectionWidth > containerWidth + 1;
  const template = `${selectable ? "44px " : ""}${ordered.map((c) => `${width(c)}px`).join(" ")}`;
  const entries = useMemo(() => {
    const result: { row: T; group?: string; key: string }[] = [];
    let previous: string | undefined;
    rows.forEach((row) => {
      const key = groupKey?.(row);
      if (groupKey && (result.length === 0 || key !== previous))
        result.push({ row, group: key || "null", key: `group:${key}:${row.id}` });
      result.push({ row, key: `row:${row.id}` });
      previous = key;
    });
    return result;
  }, [rows, groupKey]);
  useEffect(() => {
    if (container.current) container.current.scrollTop = 0;
  }, [rowIdentity, rowHeight]);
  const tracks = [
    ...(selectable ? [{ id: "__selection", width: selectionWidth, pin: "right" as const }] : []),
    ...ordered.map((column) => ({
      id: column.field,
      width: width(column),
      pin: pinsSuspended ? ("" as const) : column.pin,
    })),
  ];
  const style: CSSProperties = {
    gridTemplateColumns: template,
    minWidth: selectionWidth + totalWidth,
  };
  const pinned = (
    column: SchemaGridColumn,
    cellAppearance: CSSProperties = {},
    background = "var(--grid-row-bg, var(--schema-grid-background))"
  ): CSSProperties => {
    if (!column.pin || pinsSuspended) return cellAppearance;
    const peers = ordered.filter((c) => c.pin === column.pin),
      index = peers.findIndex((c) => c.field === column.field);
    const offset = (column.pin === "right" ? peers.slice(0, index) : peers.slice(index + 1)).reduce(
      (n, c) => n + width(c),
      0
    );
    return {
      ...cellAppearance,
      position: "sticky",
      [column.pin]: offset + (column.pin === "right" ? selectionWidth : 0),
      zIndex: 2,
      // Undefined conditional cell colors must not erase the sticky cell's
      // opaque background and reveal text scrolling underneath it.
      backgroundColor: cellAppearance.backgroundColor || background,
    };
  };
  return (
    <div className="schema-grid-frame">
      <div
        ref={container}
        className="schema-data-grid"
        data-pins-suspended={pinsSuspended || undefined}
        role="region"
        aria-label="جدول داده‌ها"
        tabIndex={0}
        dir="rtl"
        style={{ maxHeight: `min(${height}px, 70dvh)`, height: fillHeight ? `min(${height}px, 70dvh)` : undefined }}
      >
        <DataGrid
          rows={entries}
          columns={tracks}
          getRowId={(entry) => entry.key}
          scrollRef={container}
          rowHeight={rowHeight}
          dynamicRowHeight
          role="grid"
          aria-label="رکوردها"
          style={{ minWidth: style.minWidth }}
          renderHeader={(slots) => (
            <tr style={{ ...style, gridTemplateColumns: slots.map((slot) => `${slot.width}px`).join(" ") }}>
              {selectable && (
                <th className="schema-grid-selection">
                  <input
                    aria-label="انتخاب همه رکوردهای این صفحه"
                    type="checkbox"
                    checked={rows.length > 0 && rows.every((r) => selected.includes(r.id))}
                    ref={(element) => {
                      if (element)
                        element.indeterminate =
                          rows.some((row) => selected.includes(row.id)) &&
                          !rows.every((row) => selected.includes(row.id));
                    }}
                    onChange={(e) => onSelect(e.target.checked ? rows.map((r) => r.id) : [])}
                  />
                </th>
              )}
              {slots.map((slot) => {
                if (slot.gap) return <GridGap key={`gap:${slot.index}`} width={slot.width} header />;
                if (selectable && slot.index === 0) return null;
                const column = ordered[slot.index - (selectable ? 1 : 0)];
                return (
                  <th
                    scope="col"
                    data-column={column.field}
                    key={column.field}
                    style={pinned(column, {}, "var(--schema-grid-header)")}
                    draggable
                    onDragStart={() => setDrag(column.field)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      const next = columns.filter((c) => c.field !== drag),
                        source = columns.find((c) => c.field === drag);
                      if (source) {
                        next.splice(
                          next.findIndex((c) => c.field === column.field),
                          0,
                          source
                        );
                        onColumnsChange(next);
                      }
                      setDrag("");
                    }}
                  >
                    <span className="schema-grid-column-title">{column.title}</span>
                    <button
                      type="button"
                      className="schema-grid-resizer"
                      aria-label={`تغییر عرض ${column.title}`}
                      onKeyDown={(e) => {
                        if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                          e.preventDefault();
                          onColumnsChange(
                            columns.map((c) =>
                              c.field === column.field
                                ? {
                                    ...c,
                                    width: Math.min(800, Math.max(80, c.width + (e.key === "ArrowLeft" ? 20 : -20))),
                                  }
                                : c
                            )
                          );
                        }
                      }}
                      onPointerDown={(event) => {
                        event.preventDefault();
                        event.stopPropagation();
                        stopResize.current?.();
                        const origin = event.clientX,
                          initial = column.width;
                        let latest = initial;
                        let frame = 0;
                        const move = (e: PointerEvent) => {
                          latest = Math.min(800, Math.max(80, initial + origin - e.clientX));
                          if (!frame)
                            frame = requestAnimationFrame(() => {
                              frame = 0;
                              setResizing({ [column.field]: latest });
                            });
                        };
                        const cleanup = () => {
                          document.removeEventListener("pointermove", move);
                          document.removeEventListener("pointerup", done);
                          document.removeEventListener("pointercancel", done);
                          cancelAnimationFrame(frame);
                          stopResize.current = null;
                        };
                        const done = () => {
                          cleanup();
                          setResizing({});
                          onColumnsChange(columns.map((c) => (c.field === column.field ? { ...c, width: latest } : c)));
                        };
                        stopResize.current = cleanup;
                        document.addEventListener("pointermove", move);
                        document.addEventListener("pointerup", done, { once: true });
                        document.addEventListener("pointercancel", done, { once: true });
                      }}
                    >
                      ⋮
                    </button>
                  </th>
                );
              })}
            </tr>
          )}
          renderRow={({ row, group, key }, slots, index) =>
            group !== undefined ? (
              <tr key={key} data-entry-key={key} style={{ ...style, gridTemplateColumns: "1fr", minHeight: 64 }}>
                <td colSpan={slots.length} className="schema-grid-group">
                  {groupLabel?.(group) || group}
                </td>
              </tr>
            ) : (
              <tr
                key={key}
                data-entry-key={key}
                className={rowClassName?.(row)}
                aria-rowindex={index + 2}
                tabIndex={onRowClick ? 0 : undefined}
                onClick={(event) => {
                  if (
                    !(event.target as HTMLElement).closest(
                      "a,button,input,select,textarea,[role='button'],[role='menuitem']"
                    )
                  )
                    onRowClick?.(row);
                }}
                onKeyDown={(event) => {
                  if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) {
                    event.preventDefault();
                    onRowClick?.(row);
                  }
                }}
                style={{
                  ...style,
                  gridTemplateColumns: slots.map((slot) => `${slot.width}px`).join(" "),
                  ...rowStyle?.(row),
                  minHeight: rowHeight,
                }}
              >
                {selectable && (
                  <td className="schema-grid-selection">
                    <input
                      aria-label={`انتخاب رکورد ${(rows.indexOf(row) + 1).toLocaleString("fa-IR")}`}
                      type="checkbox"
                      checked={selected.includes(row.id)}
                      onChange={(e) =>
                        onSelect(e.target.checked ? [...selected, row.id] : selected.filter((id) => id !== row.id))
                      }
                    />
                  </td>
                )}
                {slots.map((slot) => {
                  if (slot.gap) return <GridGap key={`gap:${slot.index}`} width={slot.width} />;
                  if (selectable && slot.index === 0) return null;
                  const column = ordered[slot.index - (selectable ? 1 : 0)];
                  const content = renderCell(row, column);
                  return (
                    <td
                      data-column={column.field}
                      data-grid-column-index={slot.index}
                      key={column.field}
                      style={pinned(column, cellStyle?.(row, column))}
                    >
                      {typeof content === "string" || typeof content === "number" ? (
                        <span className="schema-grid-text">{content}</span>
                      ) : (
                        content
                      )}
                    </td>
                  );
                })}
              </tr>
            )
          }
          renderFooter={
            renderFooter
              ? (slots) => (
                  <tr style={{ ...style, gridTemplateColumns: slots.map((slot) => `${slot.width}px`).join(" ") }}>
                    {selectable && <td className="schema-grid-selection">کل</td>}
                    {slots.map((slot) => {
                      if (slot.gap) return <GridGap key={`gap:${slot.index}`} width={slot.width} />;
                      if (selectable && slot.index === 0) return null;
                      const column = ordered[slot.index - (selectable ? 1 : 0)];
                      return (
                        <td key={column.field} style={pinned(column, {}, "var(--schema-grid-header)")}>
                          {renderFooter?.(column)}
                        </td>
                      );
                    })}
                  </tr>
                )
              : undefined
          }
        />
      </div>
      {overflowing && (
        <p className="schema-grid-scroll-hint">
          برای دیدن همه ستون‌ها، جدول را به چپ و راست بکشید.
          {pinsSuspended ? " برای خوانایی بیشتر، ستون‌های سنجاق‌شده در این اندازه همراه جدول حرکت می‌کنند." : ""}
        </p>
      )}
    </div>
  );
}
