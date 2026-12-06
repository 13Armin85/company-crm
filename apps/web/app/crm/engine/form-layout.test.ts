import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { SchemaDrivenForm } from "@plane/ui";
import type { EntityFormSchema, FormLayoutSchema } from "@plane/ui";
import { draftFormSchema, formWithColumns, visibleFormLayout } from "./form-layout";

describe("published form column layout", () => {
  const layout: FormLayoutSchema = {
    tabs: [],
    sections: [{ id: "details", columns: 2, bindings: [{ field: "title" }, { field: "secret" }] }],
  };
  it("keeps published column counts when the ticket shows a subset of fields", () => {
    const selected = visibleFormLayout(layout, ["title"]);
    expect(selected.sections[0].columns).toBe(2);
    expect(selected.sections[0].bindings).toEqual([{ field: "title" }]);
  });
  it("retains three-column settings after saving and loading the form definition", () => {
    const saved = JSON.parse(JSON.stringify(formWithColumns(layout, 3))) as FormLayoutSchema;
    expect(visibleFormLayout(saved, ["title"]).sections[0].columns).toBe(3);
    expect(layout.sections[0].columns).toBe(2);
  });
  it.each([1, 2, 3] as const)(
    "previews %i columns immediately including inherited sections and new fields",
    (columns) => {
      const schema: EntityFormSchema = {
        entity: "ticket",
        title: "Ticket",
        schema_version: 1,
        layout,
        fields: [
          {
            id: "title",
            code: "title",
            title: "Title",
            kind: "short_text",
            config: {},
            binding: { field: "title" },
            is_active: true,
          },
        ],
      };
      const draft = formWithColumns(
        { tabs: [], sections: [{ id: "extra", columns: 1, bindings: [{ field: "new", required: true }] }] },
        columns
      );
      const library = [
        {
          id: "new",
          code: "new",
          title: "New field",
          kind: "short_text" as const,
          config: {},
          help_text: "",
          placeholder: "",
          lookup: null,
          relation_entity: null,
          is_active: true,
          used_at: null,
          hidden_from_form: false,
          show_in_summary: false,
          searchable: false,
          filterable: false,
          table_visible: false,
        },
      ];
      const preview = draftFormSchema(schema, draft, library, layout);
      expect(preview.layout.sections.map((section) => section.columns)).toEqual([columns, columns]);
      expect(preview.fields.map((field) => field.code)).toEqual(["title", "new"]);
      expect(preview.fields[1].config.required).toBe(true);
      expect(schema.fields).toHaveLength(1);
      const html = renderToStaticMarkup(
        createElement(SchemaDrivenForm, { schema: preview, values: {}, onChange: () => {} })
      );
      expect(html.match(new RegExp(`--schema-columns:${columns}`, "g"))).toHaveLength(2);
      expect(html).toContain("New field");
    }
  );
  it("retains the selected columns for an empty subtype inheriting its parent form", () => {
    const draft = formWithColumns({ tabs: [], sections: [] }, 3);
    expect(draft.columns).toBe(3);
    const schema: EntityFormSchema = { entity: "ticket", title: "Ticket", schema_version: 1, layout, fields: [] };
    expect(draftFormSchema(schema, draft, [], layout).layout.sections[0].columns).toBe(3);
  });
  it("resolves inherited global columns without overriding a subtype's own section layout", () => {
    const parent: FormLayoutSchema = { ...layout, columns: 3 };
    const draft: FormLayoutSchema = { tabs: [], sections: [{ id: "subtype", columns: 2, bindings: [] }] };
    const schema: EntityFormSchema = { entity: "ticket", title: "Ticket", schema_version: 1, layout, fields: [] };
    expect(draftFormSchema(schema, draft, [], parent).layout.sections.map((section) => section.columns)).toEqual([
      3, 2,
    ]);
  });
});
