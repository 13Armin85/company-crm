import type { GridTrack } from "./use-grid-window";

export type GridSlot = { index: number; width: number; gap?: false } | { index: number; width: number; gap: true };

/** Gaps retain physical track widths, including disjoint pinned/focused columns. */
export function gridSlots(columns: GridTrack[], indexes: number[]): GridSlot[] {
  const shown = new Set(indexes),
    slots: GridSlot[] = [];
  let gap = 0;
  columns.forEach((column, index) => {
    if (!shown.has(index)) {
      gap += column.width;
      return;
    }
    if (gap) slots.push({ index: index - 1, width: gap, gap: true });
    gap = 0;
    slots.push({ index, width: column.width });
  });
  if (gap) slots.push({ index: columns.length, width: gap, gap: true });
  return slots;
}

export function gridPinOffsets(columns: GridTrack[]) {
  const offsets = new Map<string, number>();
  for (const side of ["right", "left"] as const) {
    const peers = columns.filter((column) => column.pin === side);
    let offset = 0;
    // oxlint-disable-next-line unicorn/no-array-reverse -- Reverse a private copy for ES2022 browsers.
    for (const column of side === "right" ? peers : peers.slice().reverse()) {
      offsets.set(column.id, offset);
      offset += column.width;
    }
  }
  return offsets;
}
