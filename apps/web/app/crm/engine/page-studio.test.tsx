import { describe, expect, it } from "vitest";
import type { FormLayoutSchema } from "@plane/ui";
import type { SurfaceSchema } from "./surface";
import { keepFormColumns, tableColumnChoices } from "./page-studio";

const layout: FormLayoutSchema = {
  tabs: [],
  sections: [
    {
      id: "main",
      columns: 1,
      bindings: [{ field: "title" }, { field: "detail" }],
    },
  ],
};
const surface = {
  native_fields: [],
  native_columns: ["عنوان کار", "شناسه", "عملیات"],
  table_fields: [
    { code: "title", title: "عنوان کار", is_active: true, table_visible: true, options_surface: "ticket" },
    { code: "detail", title: "جزئیات", is_active: true, table_visible: true, options_surface: "ticket" },
    { code: "extra", title: "فیلد اضافی", is_active: true, table_visible: true, options_surface: "ticket" },
  ],
  schema: { fields: [] },
  engine_fields: [],
} as unknown as SurfaceSchema;

describe("table columns from form layout", () => {
  it("keeps creator metadata available without adding an editable creator input to the form", () => {
    const choices = tableColumnChoices(
      { ...surface, native_columns: [...surface.native_columns, "ایجادکنندهٔ تیکت"] },
      layout,
      layout.sections[0].bindings
    );
    expect(choices.filter((choice) => choice.id === "native:ایجادکنندهٔ تیکت")).toEqual([
      { id: "native:ایجادکنندهٔ تیکت", title: "ایجادکنندهٔ تیکت" },
    ]);
    expect(keepFormColumns(["native:ایجادکنندهٔ تیکت"], choices)).toEqual(["native:ایجادکنندهٔ تیکت"]);
  });
  it("offers one column per field in the form and omits unrelated native and library fields", () => {
    const bindings = layout.sections.flatMap((section) => section.bindings);
    expect(tableColumnChoices(surface, layout, bindings)).toEqual([
      { id: "native:عنوان کار", title: "عنوان کار" },
      { id: "engine:detail", title: "جزئیات" },
    ]);
  });

  it("removes old columns outside the layout and keeps a valid first column when needed", () => {
    const choices = tableColumnChoices(surface, layout, layout.sections[0].bindings);
    expect(keepFormColumns(["native:شناسه", "engine:detail", "engine:extra"], choices)).toEqual(["engine:detail"]);
    expect(keepFormColumns(["native:شناسه"], choices)).toEqual(["native:عنوان کار"]);
    expect(keepFormColumns([], choices)).toEqual([]);
  });

  it("offers a native form field when the surface has no engine field definition", () => {
    const nativeSurface = {
      ...surface,
      native_columns: ["نام نقش", "عملیات"],
      native_fields: [
        { code: "name", title: "نام نقش", aliases: ["عنوان نقش"], kind: "short_text", required: true, locked: false },
      ],
      table_fields: [],
    } as SurfaceSchema;
    const bindings = [{ field: "name" }];
    expect(
      tableColumnChoices(nativeSurface, { tabs: [], sections: [{ id: "main", columns: 1, bindings }] }, bindings)
    ).toEqual([{ id: "native:نام نقش", title: "نام نقش" }]);
  });
});
