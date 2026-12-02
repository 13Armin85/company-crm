import type { EntityFormSchema, FormValues } from "@plane/ui";

/** Server-owned fields refresh during editing while local editable changes remain intact. */
export function reconcileReadonlyFields(
  schema: EntityFormSchema,
  values: FormValues,
  baseline: FormValues,
  incoming: FormValues
) {
  let next = values;
  let previous = baseline;
  for (const field of schema.fields) {
    if (!field.config.readonly) continue;
    const value = incoming[field.code];
    if (JSON.stringify(values[field.code]) !== JSON.stringify(value)) {
      if (next === values) next = { ...values };
      next[field.code] = value;
    }
    if (JSON.stringify(baseline[field.code]) !== JSON.stringify(value)) {
      if (previous === baseline) previous = { ...baseline };
      previous[field.code] = value;
    }
  }
  return { values: next, baseline: previous };
}
