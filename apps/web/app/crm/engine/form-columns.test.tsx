import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { SchemaDrivenForm } from "@plane/ui";
import type { FormLayoutSchema } from "@plane/ui";
import type { NativeField, SurfaceSchema } from "./surface";
import { configureNativeFields, surfaceFormColumns } from "./surface";
import { surfacePreviewSchema } from "./surface-form-layout";
import { formColumnCount, formWithColumns } from "./form-layout";

const native: NativeField[] = [
  { code: "name", title: "Name", aliases: ["Name"], kind: "short_text", required: true, locked: false },
  { code: "email", title: "Email", aliases: ["Email"], kind: "email", required: false, locked: false },
  {
    code: "description",
    title: "Description",
    aliases: ["Description"],
    kind: "long_text",
    required: false,
    locked: false,
  },
];
const surface: SurfaceSchema = {
  code: "roles",
  title: "Roles",
  path: "/roles",
  engine: null,
  revision: 1,
  definition: { native: {}, fields: [], columns: [] },
  native_fields: native,
  native_columns: [],
  engine_fields: [],
  schema: { entity: "roles", title: "Extra", schema_version: 1, fields: [], layout: { tabs: [], sections: [] } },
};

describe("shared native and schema form columns", () => {
  it.each([1, 2, 3] as const)(
    "keeps %i columns in native preview and real controls without changing submitted names",
    (columns) => {
      const schema = surfacePreviewSchema(surface, { ...surface.definition, form_columns: columns });
      const preview = renderToStaticMarkup(<SchemaDrivenForm schema={schema} values={{}} onChange={() => {}} />);
      const actual = renderToStaticMarkup(
        <>
          {configureNativeFields(
            <div className="existing-form-grid">
              <label>
                <span>Name</span>
                <input name="name" defaultValue="Stored name" />
              </label>
              <label>
                <span>Email</span>
                <input name="email" />
              </label>
              <label>
                <span>Description</span>
                <textarea name="description" defaultValue="Stored text" />
              </label>
              <footer>
                <button type="submit">Save</button>
              </footer>
            </div>,
            native,
            columns
          )}
        </>
      );
      expect(preview).toContain(`data-columns="${columns}"`);
      expect(actual).toContain(`data-columns="${columns}"`);
      expect(actual).toContain('class="existing-form-grid"');
      expect(actual).toContain('name="name"');
      expect(actual).toContain('value="Stored name"');
      expect(actual).toContain("Stored text");
      expect(actual).toContain('class="surface-layout-item is-wide"');
      expect(actual).toContain('</div></div><footer><button type="submit">Save</button></footer>');
    }
  );
  it("keeps hidden native controls out of both preview and real forms", () => {
    const definition = {
      ...surface.definition,
      form_columns: 3 as const,
      native: { email: { hidden: true, title: "Private email" } },
    };
    const preview = renderToStaticMarkup(
      <SchemaDrivenForm schema={surfacePreviewSchema(surface, definition)} values={{}} onChange={() => {}} />
    );
    const actual = renderToStaticMarkup(
      <>
        {configureNativeFields(
          <label>
            <span>Email</span>
            <input name="email" />
          </label>,
          native.map((field) => Object.assign({}, field, definition.native[field.code as "email"])),
          3
        )}
      </>
    );
    expect(preview).not.toContain("Private email");
    expect(actual).not.toContain('name="email"');
  });
  it("uses published effective columns for runtime controls and preserves section-specific layouts", () => {
    expect(
      surfaceFormColumns({ ...surface, form_columns: 3, definition: { ...surface.definition, form_columns: 1 } })
    ).toBe(3);
    const mixed: FormLayoutSchema = {
      tabs: [],
      sections: [
        { id: "one", columns: 1, bindings: [] },
        { id: "two", columns: 2, bindings: [] },
      ],
    };
    expect(formColumnCount(mixed)).toBeUndefined();
    const uniform = formWithColumns(mixed, 3);
    expect(formColumnCount(uniform)).toBe(3);
    expect(mixed.sections.map((section) => section.columns)).toEqual([1, 2]);
  });
  it("preserves resolved section overrides in an inherited schema", () => {
    const schema = surfacePreviewSchema(surface, surface.definition);
    schema.layout.columns = 3;
    schema.layout.sections[0].columns = 1;
    const html = renderToStaticMarkup(<SchemaDrivenForm schema={schema} values={{}} onChange={() => {}} />);
    expect(html).toContain("--schema-columns:1");
    expect(html).toContain("--schema-columns:2");
  });
});
