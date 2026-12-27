import type { EntityDefinition } from "./engine/api";

export const NO_TICKET_TYPES = "__none__";

/** The same active, configured types used by the ticket creation form. */
export function ticketTypeOptions(entities: EntityDefinition[]) {
  const root = entities.find((entity) => entity.code === "ticket" && !entity.parent);
  if (!root) return [];
  return (
    entities
      .filter((entity) => entity.parent === root.id && entity.is_active)
      .slice()
      // oxlint-disable-next-line unicorn/no-array-sort -- Sort a private copy; retain the ES2022 target.
      .sort(
        (left, right) =>
          (left.ticket_type_order ?? Number.MAX_SAFE_INTEGER) - (right.ticket_type_order ?? Number.MAX_SAFE_INTEGER) ||
          left.title.localeCompare(right.title, "fa")
      )
  );
}

/** null is all types; an explicit empty selection must match no work. */
export function selectedTicketTypes(params: URLSearchParams): string[] | null {
  if (!params.has("ticket_types")) return null;
  const value = params.get("ticket_types");
  return value === NO_TICKET_TYPES || !value ? [] : [...new Set(value.split(",").filter(Boolean))];
}

/** An explicit empty filter stays empty; stale/inactive types must not silently hide all work. */
export function validTicketTypeSelection(selection: string[] | null, options: { code: string }[]) {
  if (!selection?.length) return selection;
  const active = new Set(options.map((option) => option.code));
  const valid = selection.filter((code) => active.has(code));
  return valid.length ? valid : null;
}

export function ticketTypeQueryValue(selection?: string[] | null) {
  return selection == null ? undefined : selection.length ? selection : NO_TICKET_TYPES;
}

export function ticketTypeFilterParams(params: URLSearchParams, selection: string[] | null) {
  const next = new URLSearchParams(params);
  next.delete("work_group");
  if (selection === null) next.delete("ticket_types");
  else next.set("ticket_types", selection.length ? [...new Set(selection)].join(",") : NO_TICKET_TYPES);
  return next;
}

export function toggleTicketType(selection: string[] | null, code: string, options: { code: string }[]) {
  const current = selection ?? options.map((option) => option.code);
  const next = current.includes(code) ? current.filter((item) => item !== code) : [...current, code];
  return options.length > 0 && options.every((option) => next.includes(option.code)) ? null : next;
}
