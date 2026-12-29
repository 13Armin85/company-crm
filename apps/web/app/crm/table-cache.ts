import type { Issue } from "./types";

type WorkRows = { rows: Issue[]; results?: unknown[] };
const owners = new WeakMap<Issue, Map<keyof Issue, symbol>>();
const changedKeys = (before: Issue, after: Issue) =>
  (Array.from(new Set([...Object.keys(before), ...Object.keys(after)])) as (keyof Issue)[]).filter(
    (key) => before[key] !== after[key]
  );

/** Preserve every unrelated record/reference in both legacy lists and page envelopes. */
export function updateCachedWork(value: unknown, id: string, update: (issue: Issue) => Issue): unknown {
  if (Array.isArray(value)) {
    const index = value.findIndex((item) => item?.id === id);
    if (index < 0) return value;
    if (!owners.has(value[index])) owners.set(value[index], new Map());
    const next = update(value[index] as Issue);
    if (next !== value[index] && !owners.has(next)) {
      const ownership = new Map(owners.get(value[index]));
      const token = Symbol();
      for (const key of changedKeys(value[index], next)) ownership.set(key, token);
      owners.set(next, ownership);
    }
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
  return updateCachedWork(current, id, (row) => {
    if (row === projected) return previous;
    const projectionOwners = owners.get(projected);
    if (!projectionOwners) return row;
    const rollback = changedKeys(previous, projected).filter(
      (key) => row[key] === projected[key] && owners.get(row)?.get(key) === projectionOwners.get(key)
    );
    if (!rollback.length) return row;
    const restored = { ...row };
    const restoredOwners = new Map(owners.get(row));
    for (const key of rollback) {
      if (Object.hasOwn(previous, key)) Object.assign(restored, { [key]: previous[key] });
      else delete restored[key];
      const owner = owners.get(previous)?.get(key);
      if (owner) restoredOwners.set(key, owner);
      else restoredOwners.delete(key);
    }
    owners.set(restored, restoredOwners);
    return restored;
  });
}

/** Late responses cannot replace a newer acknowledged server revision. */
export function reconcileCachedWork(current: unknown, incoming: Pick<Issue, "id"> & Partial<Issue>): unknown {
  return updateCachedWork(current, incoming.id, (row) =>
    row.revision !== undefined && incoming.revision !== undefined && row.revision > incoming.revision
      ? row
      : { ...row, ...incoming }
  );
}

export function tableAccessScope(
  userId: string | undefined,
  access: { permissions?: string[]; role_grants?: unknown; explanations?: unknown } | undefined
) {
  if (!userId || !access) return "";
  // oxlint-disable-next-line unicorn/no-array-sort -- Deterministic copy, no ES2023 dependency.
  return JSON.stringify([userId, [...(access.permissions ?? [])].sort(), access.role_grants, access.explanations]);
}
