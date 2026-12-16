import type { EntityFormSchema, FormValues } from "@plane/ui";

/** Preserve explicit initial values, including null/false/zero. Resolve defaults in the chosen project. */
export function creationFormValues(schema: EntityFormSchema, initial: FormValues = {}): FormValues {
  const values = { ...schema.defaults, ...initial };
  for (const field of schema.fields) {
    const scopes = field.config.scope_defaults;
    if (!scopes || Object.hasOwn(initial, field.code)) continue;
    const parent = String(values[field.config.depends_on || "project"] || "");
    values[field.code] = scopes[parent] ?? null;
  }
  return values;
}

/** A changed parent resets its dependent selection to that scope's configured creation default. */
export function changedCreationScope(schema: EntityFormSchema, previous: FormValues, next: FormValues): FormValues {
  let result = next;
  for (const field of schema.fields) {
    const scopes = field.config.scope_defaults;
    const dependency = field.config.depends_on || "project";
    if (!scopes || field.config.readonly || previous[dependency] === next[dependency] || next[field.code] != null)
      continue;
    if (result === next) result = { ...next };
    result[field.code] = scopes[String(next[dependency] || "")] ?? null;
  }
  return result;
}
