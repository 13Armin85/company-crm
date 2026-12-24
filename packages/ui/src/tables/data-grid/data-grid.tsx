import { Fragment, cloneElement, memo, useMemo } from "react";
import type { CSSProperties, ReactElement, ReactNode, RefObject, TableHTMLAttributes } from "react";
import {
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  getGroupedRowModel,
  getExpandedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import type { ColumnDef, Row, Table, TableOptions, TableState } from "@tanstack/react-table";
import { gridSlots } from "./grid-model";
import type { GridSlot } from "./grid-model";
import { useGridWindow } from "./use-grid-window";

export type DataGridColumn<T> = {
  id: string;
  width: number;
  pin?: "left" | "right" | "";
  accessor?: (row: T) => unknown;
};
export type DataGridProps<T> = {
  rows: T[];
  columns: DataGridColumn<T>[];
  getRowId: (row: T) => string;
  scrollRef: RefObject<HTMLDivElement | null>;
  rowHeight?: number;
  dynamicRowHeight?: boolean;
  virtualize?: boolean;
  tableState?: Partial<TableState>;
  columnDefs?: ColumnDef<T>[];
  tableOptions?: Partial<
    Pick<
      TableOptions<T>,
      | "onStateChange"
      | "onSortingChange"
      | "onColumnFiltersChange"
      | "onColumnVisibilityChange"
      | "onColumnOrderChange"
      | "onColumnSizingChange"
      | "onColumnPinningChange"
      | "onRowSelectionChange"
      | "onGroupingChange"
      | "onExpandedChange"
      | "onPaginationChange"
      | "manualPagination"
      | "manualSorting"
      | "manualFiltering"
      | "manualGrouping"
    >
  >;
  renderHeader: (slots: GridSlot[], model: Table<T>) => ReactNode;
  renderRow: (
    row: T,
    slots: GridSlot[],
    index: number,
    model: Row<T>
  ) => ReactElement<React.HTMLAttributes<HTMLTableRowElement>>;
  renderFooter?: (slots: GridSlot[], model: Table<T>) => ReactNode;
  tableRef?: RefObject<HTMLTableElement | null>;
} & Omit<TableHTMLAttributes<HTMLTableElement>, "children">;

/** Headless table state and one shared, accessible two-axis DOM window. */
export function DataGrid<T>({
  rows: data,
  columns,
  getRowId,
  scrollRef,
  rowHeight = 64,
  dynamicRowHeight = false,
  virtualize = true,
  tableState,
  columnDefs,
  tableOptions,
  renderHeader,
  renderRow,
  renderFooter,
  tableRef,
  ...props
}: DataGridProps<T>) {
  const defs = useMemo<ColumnDef<T>[]>(
    () =>
      columns.map((column) => ({
        id: column.id,
        size: column.width,
        accessorFn: column.accessor ?? (() => undefined),
      })),
    [columns]
  );
  const table = useReactTable({
    data,
    columns: columnDefs ?? defs,
    getRowId,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getGroupedRowModel: getGroupedRowModel(),
    getExpandedRowModel: getExpandedRowModel(),
    state: tableState,
    manualPagination: true,
    manualFiltering: true,
    manualSorting: true,
    manualGrouping: true,
    autoResetPageIndex: false,
    ...tableOptions,
  });
  const state = table.getState();
  const leafColumns = table.getVisibleLeafColumns();
  const columnSizing = state.columnSizing;
  const pinning = tableState?.columnPinning;
  const activeColumns = useMemo(() => {
    const source = new Map(columns.map((column, index) => [column.id, { column, index }]));
    return leafColumns.flatMap((column) => {
      const current = source.get(column.id);
      return current
        ? [
            {
              ...current.column,
              width: Math.min(
                column.columnDef.maxSize ?? Number.MAX_SAFE_INTEGER,
                Math.max(column.columnDef.minSize ?? 20, columnSizing[column.id] ?? column.getSize())
              ),
              pin: pinning ? column.getIsPinned() || "" : current.column.pin,
              index: current.index,
            },
          ]
        : [];
    });
  }, [columns, leafColumns, columnSizing, pinning]);
  const model = table.getRowModel().rows;
  const keys = useMemo(() => model.map((row) => row.id), [model]);
  const window = useGridWindow({
    scrollRef,
    rowKeys: keys,
    columns: activeColumns,
    rowHeight,
    dynamic: dynamicRowHeight,
  });
  const indexes =
    virtualize && window.horizontal
      ? window.cols.getVirtualItems().map((item) => item.index)
      : activeColumns.map((_, i) => i);
  const slotKey = indexes.join(",");
  const slots = useMemo(
    () =>
      gridSlots(activeColumns, slotKey.split(",").filter(Boolean).map(Number)).map((slot) =>
        slot.gap ? slot : Object.assign({}, slot, { index: activeColumns[slot.index].index })
      ),
    [activeColumns, slotKey]
  );
  const virtualRows =
    virtualize && window.vertical
      ? window.rows.getVirtualItems()
      : model.map((_, index) => ({ index, start: index * rowHeight, end: (index + 1) * rowHeight, key: keys[index] }));
  const first = virtualRows[0],
    last = virtualRows.at(-1);
  // SSR retains a bounded first page for accessible first paint and hydration.
  const shown = virtualRows.length
    ? virtualRows
    : model
        .slice(0, 14)
        .map((_, index) => ({ index, start: index * rowHeight, end: (index + 1) * rowHeight, key: keys[index] }));
  const spacer = (key: string, height: number) =>
    height > 0 ? (
      <tr key={key} aria-hidden="true" data-grid-spacer="true">
        <td colSpan={Math.max(1, slots.length)} style={{ height, padding: 0, border: 0, lineHeight: 0 }} />
      </tr>
    ) : null;
  return (
    <table
      {...props}
      ref={tableRef}
      aria-rowcount={model.length + 1 + (renderFooter ? 1 : 0)}
      aria-colcount={columns.length}
      data-grid-virtual="true"
      onFocusCapture={(event) => {
        props.onFocusCapture?.(event);
        const row = (event.target as HTMLElement).closest<HTMLElement>("tr[data-index]");
        const cell = (event.target as HTMLElement).closest<HTMLElement>("[data-grid-column-index]");
        if (row)
          window.setFocus({
            row: keys[Number(row.dataset.index)],
            column: cell ? columns[Number(cell.dataset.gridColumnIndex)]?.id : undefined,
          });
      }}
      onBlurCapture={(event) => {
        props.onBlurCapture?.(event);
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) window.setFocus(null);
      }}
    >
      <colgroup>
        {slots.map((slot) => (
          <col
            key={`${slot.gap ? "gap" : "column"}:${slot.index}`}
            data-column={slot.gap ? undefined : columns[slot.index]?.id}
            style={{ width: slot.width }}
          />
        ))}
      </colgroup>
      <thead>{renderHeader(slots, table)}</thead>
      <tbody>
        {spacer("before", first?.start ?? 0)}
        {shown.map((item, index) => {
          const row = model[item.index];
          if (!row) return null;
          const previous = shown[index - 1];
          const gap = previous ? item.start - previous.end : 0;
          return (
            <Fragment key={row.id}>
              {spacer(`gap:${row.id}`, gap)}
              <MeasuredRow
                row={row.original}
                model={row}
                index={item.index}
                slots={slots}
                renderRow={renderRow}
                measure={dynamicRowHeight ? window.rows.measureElement : undefined}
              />
            </Fragment>
          );
        })}
        {virtualize &&
          spacer("after", Math.max(0, window.rows.getTotalSize() - (last?.end ?? shown.length * rowHeight)))}
      </tbody>
      {renderFooter && <tfoot>{renderFooter(slots, table)}</tfoot>}
    </table>
  );
}

const MeasuredRow = memo(function MeasuredRow<T>({
  row,
  model,
  index,
  slots,
  renderRow,
  measure,
}: {
  row: T;
  model: Row<T>;
  index: number;
  slots: GridSlot[];
  renderRow: DataGridProps<T>["renderRow"];
  measure?: (element: HTMLTableRowElement | null) => void;
}) {
  return cloneElement(renderRow(row, slots, index, model), {
    "data-index": index,
    "aria-rowindex": index + 2,
    ref: measure,
  } as React.HTMLAttributes<HTMLTableRowElement>);
}) as typeof MeasuredRowComponent;

declare function MeasuredRowComponent<T>(props: {
  row: T;
  model: Row<T>;
  index: number;
  slots: GridSlot[];
  renderRow: DataGridProps<T>["renderRow"];
  measure?: (element: HTMLTableRowElement | null) => void;
}): ReactElement;

export function GridGap({ width, header = false, style }: { width: number; header?: boolean; style?: CSSProperties }) {
  const Tag = header ? "th" : "td";
  return (
    <Tag
      aria-hidden="true"
      data-grid-gap="true"
      style={{ width, minWidth: width, maxWidth: width, padding: 0, border: 0, ...style }}
    />
  );
}
