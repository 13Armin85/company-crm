import type { FormLayoutSchema, SchemaField } from "@plane/ui";
import type { SurfaceDefinition, SurfaceSchema } from "./surface";
import { draftFormSchema } from "./form-layout";
import type { FieldDefinition } from "./api";

/** Use the saved native settings and the same schema renderer as the actual extra fields. */
export function surfacePreviewSchema(
  surface: SurfaceSchema,
  definition: SurfaceDefinition,
  form?: FormLayoutSchema,
  createdFields: FieldDefinition[] = []
) {
  const native: SchemaField[] = surface.native_fields.map((field) => {
    const config = { ...field, ...definition.native[field.code] };
    const code = `native_${field.code}`;
    return {
      id: code,
      code,
      title: config.title,
      kind: field.kind,
      is_active: true,
      config: {
        required: config.required,
        hidden: config.hidden,
        placeholder: config.placeholder,
      },
      binding: { field: code },
    };
  });
  const columns = definition.form_columns || 2;
  const layout: FormLayoutSchema = form || {
    columns,
    tabs: [],
    sections: [
      { id: "native", columns, bindings: native.map((field) => field.binding) },
      { id: "extra", columns, title: "اطلاعات تکمیلی", bindings: definition.fields },
    ],
  };
  const schema = {
    ...surface.schema,
    fields: [
      ...native,
      ...createdFields.map((field) => ({ ...field, binding: { field: field.code } })),
      ...surface.engine_fields,
      ...surface.schema.fields,
    ],
  };
  return draftFormSchema(schema, layout, schema.fields);
}
