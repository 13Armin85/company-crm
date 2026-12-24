import { useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Virtualizer, elementScroll, observeElementOffset, observeElementRect } from "@tanstack/react-virtual";
import type { PartialKeys, VirtualizerOptions } from "@tanstack/react-virtual";

type Options<T extends Element> = PartialKeys<
  VirtualizerOptions<HTMLDivElement, T>,
  "observeElementRect" | "observeElementOffset" | "scrollToFn"
>;
const useClientLayoutEffect = typeof document === "undefined" ? useEffect : useLayoutEffect;

/** Both axes publish their latest ranges in one frame, rather than two flushes. */
export function useGridVirtualizers(
  rowOptions: Options<HTMLTableRowElement>,
  columnOptions: Options<HTMLTableCellElement>
) {
  const [, render] = useReducer((version: number) => version + 1, 0);
  const pending = useRef<number | null>(null);
  const changed = (_instance: unknown, scrolling: boolean) => {
    if (!scrolling) {
      render();
      return;
    }
    if (pending.current !== null) return;
    pending.current = requestAnimationFrame(() => {
      pending.current = null;
      flushSync(render);
    });
  };
  const row = { observeElementRect, observeElementOffset, scrollToFn: elementScroll, ...rowOptions, onChange: changed };
  const column = {
    observeElementRect,
    observeElementOffset,
    scrollToFn: elementScroll,
    ...columnOptions,
    onChange: changed,
  };
  const [rows] = useState(() => new Virtualizer<HTMLDivElement, HTMLTableRowElement>(row));
  const [cols] = useState(() => new Virtualizer<HTMLDivElement, HTMLTableCellElement>(column));
  rows.setOptions(row);
  cols.setOptions(column);
  // Match the pinned TanStack React adapter's lifecycle; only its scroll
  // notification scheduling differs, so both axes share one React commit.
  useClientLayoutEffect(() => {
    const stopRows = rows._didMount(),
      stopColumns = cols._didMount();
    return () => {
      if (pending.current !== null) cancelAnimationFrame(pending.current);
      pending.current = null;
      stopRows();
      stopColumns();
    };
  }, [rows, cols]);
  useClientLayoutEffect(() => {
    rows._willUpdate();
    cols._willUpdate();
  });
  return { rows, cols };
}
