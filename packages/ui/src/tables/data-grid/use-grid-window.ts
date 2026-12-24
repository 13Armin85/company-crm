import { useCallback, useEffect, useState } from "react";
import type { RefObject } from "react";
import { defaultRangeExtractor } from "@tanstack/react-virtual";
import { useGridVirtualizers } from "./use-grid-virtualizers";

export type GridTrack = { id: string; width: number; pin?: "left" | "right" | "" };

/** Shared two-axis window for both CRM and schema tables. Keys outlive the viewport. */
export function useGridWindow({
  scrollRef,
  rowKeys,
  columns,
  rowHeight,
  dynamic = false,
}: {
  scrollRef: RefObject<HTMLDivElement | null>;
  rowKeys: string[];
  columns: GridTrack[];
  rowHeight: number;
  dynamic?: boolean;
}) {
  const [scrollElement, setScrollElement] = useState<HTMLDivElement | null>(null);
  // The scroll host can belong to a parent component (TableScroll). Its ref is
  // attached after child layout effects; subscribe after the host has committed.
  useEffect(() => {
    setScrollElement(scrollRef.current);
  }, [scrollRef]);
  const [focus, setFocus] = useState<{ row: string; column?: string } | null>(null);
  const getRowKey = useCallback((index: number) => rowKeys[index], [rowKeys]);
  const getColumnKey = useCallback((index: number) => columns[index].id, [columns]);
  const rowRange = useCallback(
    (range: Parameters<typeof defaultRangeExtractor>[0]) => {
      const indexes = defaultRangeExtractor(range);
      const focused = focus ? rowKeys.indexOf(focus.row) : -1;
      if (focused >= 0 && !indexes.includes(focused)) indexes.push(focused);
      // oxlint-disable-next-line unicorn/no-array-sort -- Private numerical projection, ES2022 target.
      return indexes.sort((a, b) => a - b);
    },
    [focus, rowKeys]
  );
  const columnRange = useCallback(
    (range: Parameters<typeof defaultRangeExtractor>[0]) => {
      const indexes = new Set(defaultRangeExtractor(range));
      columns.forEach((column, index) => {
        if (column.pin) indexes.add(index);
      });
      const focused = focus ? columns.findIndex((column) => column.id === focus.column) : -1;
      if (focused >= 0) indexes.add(focused);
      // oxlint-disable-next-line unicorn/no-array-sort -- Private numerical projection, ES2022 target.
      return [...indexes].sort((a, b) => a - b);
    },
    [columns, focus]
  );
  const vertical = rowKeys.length > 20;
  const horizontal = columns.length > 12;
  const { rows, cols } = useGridVirtualizers(
    {
      enabled: vertical,
      count: rowKeys.length,
      getScrollElement: () => scrollElement,
      getItemKey: getRowKey,
      estimateSize: () => rowHeight,
      overscan: 4,
      rangeExtractor: rowRange,
      initialRect: { width: 1000, height: 640 },
      measureElement: dynamic
        ? (element, entry) => entry?.borderBoxSize?.[0]?.blockSize ?? element.offsetHeight
        : undefined,
    },
    {
      count: columns.length,
      getScrollElement: () => scrollElement,
      horizontal: true,
      isRtl: true,
      getItemKey: getColumnKey,
      estimateSize: (index) => columns[index].width,
      overscan: 2,
      rangeExtractor: columnRange,
      enabled: horizontal,
      initialRect: { width: 1000, height: 640 },
    }
  );
  const sizes = columns.map((column) => `${column.id}:${column.width}`).join(",");
  useEffect(() => {
    rows.measure();
  }, [rowHeight, rows]);
  useEffect(() => {
    cols.measure();
  }, [sizes, cols]);
  return { rows, cols, horizontal, vertical, setFocus };
}
