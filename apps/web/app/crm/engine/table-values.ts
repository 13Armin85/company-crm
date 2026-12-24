import type { FormValues, SchemaField, SchemaOption } from "@plane/ui";
import { persianDate, plainText } from "../utils";

export type ReferenceLabels = Record<string, Record<string, Pick<SchemaOption, "title" | "color">>>;
export type SurfaceData = { values: Record<string, FormValues>; labels?: ReferenceLabels };

/** Batch transport limits must not truncate the selected values or the page's rows. */
export function identifierBatches(ids: string[], size = 100): string[][] {
  const unique = [...new Set(ids)];
  const batches: string[][] = [];
  for (let index = 0; index < unique.length; index += size) batches.push(unique.slice(index, index + size));
  return batches;
}

export function mergeSurfaceData(responses: SurfaceData[]): SurfaceData {
  const result: SurfaceData = { values: {}, labels: {} };
  for (const response of responses) {
    for (const [id, values] of Object.entries(response.values)) result.values[id] = { ...result.values[id], ...values };
    for (const [field, names] of Object.entries(response.labels || {}))
      result.labels![field] = Object.assign(result.labels![field] || {}, names);
  }
  return result;
}

/** One text representation for visible cells, grouping and client CSV exports. */
export function surfaceValueText(
  field: SchemaField,
  value: FormValues[string] | undefined,
  names?: ReferenceLabels[string]
): string {
  if (value == null || value === "") return "";
  if (typeof value === "boolean") return value ? "بله" : "خیر";
  if (field.kind === "date" || field.kind === "datetime")
    return persianDate(String(value), field.kind === "datetime" ? { hour: "2-digit", minute: "2-digit" } : undefined);
  if (typeof value === "object" && !Array.isArray(value))
    return `${persianDate(value.start)} تا ${persianDate(value.end)}`;
  const values = Array.isArray(value) ? value : [value];
  return values.map((item) => plainText(names?.[String(item)]?.title ?? item)).join("، ");
}
