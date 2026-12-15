export const SELECTION_COLUMN_WIDTH = 64;

/** Keep a page selection distinct and bounded without dropping off-page IDs. */
export function selectTableRows(current: string[], page: string[], checked: boolean, limit = Infinity): string[] {
  const visible = new Set(page);
  if (!checked) return current.filter((id) => !visible.has(id));
  return [...new Set([...current, ...page])].slice(0, limit);
}

export function tableSelectionState(current: string[], page: string[], limit = Infinity) {
  const ids = new Set(current);
  const selected = page.filter((id) => ids.has(id)).length;
  const available = Math.max(0, limit - (ids.size - selected));
  const capacity = Math.min(page.length, available);
  const checked = capacity > 0 && selected >= capacity;
  return { checked, mixed: selected > 0 && !checked };
}
