import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SchemaDrivenForm, changeFormValue } from "@plane/ui";
import type { EntityFormSchema } from "@plane/ui";
import { draftFormSchema } from "./form-layout";

const schema: EntityFormSchema = {
  entity: "ticket",
  title: "کار",
  schema_version: 1,
  layout: {
    tabs: [],
    sections: [{ id: "main", columns: 2, bindings: [{ field: "project" }, { field: "subsystems" }] }],
  },
  fields: [
    {
      id: "project",
      code: "project",
      title: "پروژه",
      kind: "relation",
      relation_entity: "project",
      config: {},
      binding: { field: "project" },
      is_active: true,
    },
    {
      id: "subsystems",
      code: "subsystems",
      title: "زیرسیستم",
      kind: "relation",
      relation_entity: "subsystems",
      config: { depends_on: "project", parent_required: true, multiple: true },
      binding: { field: "subsystems" },
      is_active: true,
    },
  ],
};

describe("project-dependent subsystem controls", () => {
  it("disables the subsystem picker until a project is selected", () => {
    const render = (project: string | null) =>
      renderToStaticMarkup(
        <SchemaDrivenForm schema={schema} values={{ project, subsystems: [] }} onChange={() => {}} />
      );
    expect(render(null)).toMatch(/<fieldset[^>]*disabled=""/);
    expect(render(null)).toContain("ابتدا پروژه را انتخاب کنید");
    expect(render("project-a")).not.toMatch(/<fieldset[^>]*disabled=""/);
  });
  it("clears old subsystem selections atomically when the project changes or is cleared", () => {
    const original = { project: "project-a", subsystems: ["subsystem-a"], title: "Keep the draft" };
    for (const project of ["project-b", null]) {
      const next = changeFormValue(schema, original, "project", project);
      expect(next.subsystems).toEqual([]);
      expect(next.title).toBe("Keep the draft");
    }
    expect(original.subsystems).toEqual(["subsystem-a"]);
  });
  it("preserves the current selection and state identity when the same project is selected again", () => {
    const values = { project: "project-a", subsystems: ["subsystem-a"] };
    expect(changeFormValue(schema, values, "project", "project-a")).toBe(values);
  });
  it("keeps the server dependency when previewing a field reused from another form", () => {
    const preview = draftFormSchema(schema, schema.layout, [
      {
        id: "subsystems",
        code: "subsystems",
        title: "زیرسیستم",
        kind: "relation",
        config: { multiple: true, relation_id: "project-relation" },
        lookup: null,
        relation_entity: "subsystems",
        is_active: true,
        help_text: "",
        placeholder: "",
        used_at: null,
        hidden_from_form: false,
        show_in_summary: false,
        searchable: false,
        filterable: false,
        table_visible: true,
      },
    ]);
    expect(preview.fields.find((field) => field.code === "subsystems")?.config.parent_required).toBe(true);
    expect(preview.fields.find((field) => field.code === "subsystems")?.config.depends_on).toBe("project");
    expect(preview.fields.find((field) => field.code === "subsystems")?.config.relation_id).toBeUndefined();
  });
});
