import type { EntityFormSchema, FormLayoutSchema, SchemaField } from "@plane/ui";
import type { FieldDefinition } from "./api";

export function visibleFormLayout(layout: FormLayoutSchema, fields: string[]): FormLayoutSchema {
  const allowed = new Set(fields);
  return {
    ...layout,
    sections: layout.sections
      .map((section) => ({
        ...section,
        bindings: section.bindings.filter((binding) => allowed.has(binding.field)),
      }))
      .filter((section) => section.bindings.length > 0),
  };
}

export function formWithColumns(layout: FormLayoutSchema, columns: 1 | 2 | 3): FormLayoutSchema {
  return { ...layout, columns, sections: layout.sections.map((section) => ({ ...section, columns })) };
}

export function formColumnCount(layout: FormLayoutSchema) {
  return (
    layout.columns ||
    (layout.sections.every((section) => section.columns === layout.sections[0]?.columns)
      ? layout.sections[0]?.columns
      : undefined)
  );
}

export function draftFormSchema(
  schema: EntityFormSchema,
  draft: FormLayoutSchema,
  library: (FieldDefinition | SchemaField)[],
  inherited?: FormLayoutSchema | null
): EntityFormSchema {
  // eslint-disable-next-line oxc/no-map-spread -- Parent form state must remain immutable.
  const inheritedSections = (inherited?.sections || []).map((section) => ({
    ...section,
    columns: inherited?.columns || section.columns,
  }));
  // eslint-disable-next-line oxc/no-map-spread -- Draft state and inherited form sections must stay immutable.
  const sections = [...inheritedSections, ...draft.sections].map((section) => ({
    ...section,
    columns: draft.columns || section.columns,
  }));
  const tabs = [...(inherited?.tabs || []), ...draft.tabs].filter(
    (tab, index, all) => all.findIndex((item) => item.id === tab.id) === index
  );
  const fields: SchemaField[] = [];
  for (const binding of sections.flatMap((section) => section.bindings)) {
    const definition =
      library.find((field) => field.code === binding.field) ||
      schema.fields.find((field) => field.code === binding.field);
    if (!definition || fields.some((field) => field.code === binding.field)) continue;
    // Keep contextual server rules (e.g. project-scoped choices) in the draft preview.
    const config = { ...(schema.fields.find((field) => field.code === binding.field)?.config || definition.config) };
    for (const key of [
      "required",
      "hidden",
      "readonly",
      "default",
      "required_if",
      "visible_if",
      "editable_after_create",
    ] as const)
      if (binding[key] !== undefined) Object.assign(config, { [key]: binding[key] });
    fields.push({ ...definition, title: binding.title || definition.title, config, binding });
  }
  return { ...schema, layout: { tabs, sections, ...(draft.columns ? { columns: draft.columns } : {}) }, fields };
}
