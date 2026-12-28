import type { EntityFormSchema, FormValues } from "@plane/ui";

/** Local intent belongs to the revision originally opened, never to a later refetch. */
export function recordChanges(values: FormValues, baseline: FormValues): FormValues {
  return Object.fromEntries(
    [...new Set([...Object.keys(baseline), ...Object.keys(values)])]
      .filter((key) => JSON.stringify(values[key]) !== JSON.stringify(baseline[key]))
      .map((key) => [key, values[key] === undefined ? null : values[key]])
  );
}

/** Explicit merge: untouched fields come from the server; only local edits are retained. */
export function mergeRecordChanges(values: FormValues, baseline: FormValues, incoming: FormValues): FormValues {
  return { ...incoming, ...recordChanges(values, baseline) };
}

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
