import type { SchemaOption } from "@plane/ui";
import { KANBAN_STATUS_CODES, kanbanStatusCode } from "../kanban-statuses";
import { WORK_STATUS_LABELS } from "../work-statuses";
import type { ViewField, ViewResult } from "./view-types";

export function isWorkStatusField(field?: ViewField) {
  return Boolean(
    field &&
    (field.lookup === "task-status" || ["work_states", "project_states"].includes(String(field.config.provider)))
  );
}

export function workKanbanColumns(labels: ViewResult["labels"][string] = {}) {
  return KANBAN_STATUS_CODES.map((code) => ({
    value: code,
    title: WORK_STATUS_LABELS[code],
    values: new Set([
      code,
      ...Object.keys(labels).filter((value) => kanbanStatusCode(labels[value].code || labels[value].title) === code),
    ]),
  }));
}

/** Resolve the destination against the moved record's own project, not another project's state UUID. */
export async function resolveWorkKanbanValue(
  field: ViewField,
  record: string,
  value: string,
  load: (field: ViewField, params: Record<string, string>) => Promise<{ results: (SchemaOption & { code?: string })[] }>
) {
  const code = kanbanStatusCode(value);
  if (!code) throw new Error("ستون وضعیت معتبر نیست.");
  const options = await load(field, {
    record,
    search: "",
    page_size: "100",
    ...(["work_states", "project_states"].includes(String(field.config.provider)) ? { record_scope: "true" } : {}),
  });
  const target =
    options.results.find((option) => !option.disabled && kanbanStatusCode(option.code || option.id) === code) ??
    options.results.find((option) => !option.disabled && !option.code && kanbanStatusCode(option.title) === code);
  if (!target) throw new Error(`وضعیت «${WORK_STATUS_LABELS[code]}» برای این کار قابل انتخاب نیست.`);
  return target.id;
}
