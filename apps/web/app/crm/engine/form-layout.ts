import type { FormLayoutSchema } from "@plane/ui";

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
  return { ...layout, sections: layout.sections.map((section) => ({ ...section, columns })) };
}
