import { describe, expect, it } from "vitest";
import type { FormLayoutSchema } from "@plane/ui";
import { formWithColumns, visibleFormLayout } from "./form-layout";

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
});
