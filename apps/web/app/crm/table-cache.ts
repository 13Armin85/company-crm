import type { Issue } from "./types";

type WorkRows = { rows: Issue[]; results?: unknown[] };

/** Preserve every unrelated record/reference in both legacy lists and page envelopes. */
export function updateCachedWork(value: unknown, id: string, update: (issue: Issue) => Issue): unknown {
  if (Array.isArray(value)) {
    const index = value.findIndex((item) => item?.id === id);
    if (index < 0) return value;
    const next = update(value[index] as Issue);
    return next === value[index] ? value : value.map((item, position) => (position === index ? next : item));
  }
  if (!value || typeof value !== "object" || !Array.isArray((value as WorkRows).rows)) return value;
  const page = value as WorkRows;
  const rows = updateCachedWork(page.rows, id, update) as Issue[];
  return rows === page.rows ? value : { ...page, rows };
}

/** Roll back only our own row projection, so overlapping mutations cannot undo each other. */
export function rollbackCachedWork(current: unknown, before: unknown, optimistic: unknown, id: string): unknown {
  const rows = (value: unknown) =>
    Array.isArray(value)
      ? (value as Issue[])
      : value && typeof value === "object" && Array.isArray((value as WorkRows).rows)
        ? (value as WorkRows).rows
        : [];
  const previous = rows(before).find((row) => row.id === id),
    projected = rows(optimistic).find((row) => row.id === id);
  if (!previous || !projected) return current;
  return updateCachedWork(current, id, (row) => (row === projected ? previous : row));
}

export function tableAccessScope(
  userId: string | undefined,
  access: { permissions?: string[]; role_grants?: unknown; explanations?: unknown } | undefined
) {
  if (!userId || !access) return "";
  // oxlint-disable-next-line unicorn/no-array-sort -- Deterministic copy, no ES2023 dependency.
  return JSON.stringify([userId, [...(access.permissions ?? [])].sort(), access.role_grants, access.explanations]);
}
