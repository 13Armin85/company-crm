import { describe, expect, it } from "vitest";
import type { EntityFormSchema } from "@plane/ui";
import { changedCreationScope, creationFormValues } from "./form-defaults";

const schema: EntityFormSchema = {
  entity: "ticket",
  title: "تیکت",
  schema_version: 1,
  defaults: { status: "todo", count: 4, enabled: true },
  layout: { sections: [], tabs: [] },
  fields: [
    {
      id: "status",
      code: "status",
      title: "وضعیت",
      kind: "select",
      is_active: true,
      binding: { field: "status" },
      config: {
        provider: "work_states",
        depends_on: "project",
        scope_defaults: { "": "todo", p1: "state-p1", p2: "state-p2" },
      },
    },
  ],
};

describe("creation defaults and project status scopes", () => {
  it("loads configured defaults and preserves explicit empty, false and zero overrides", () => {
    expect(creationFormValues(schema)).toEqual({ status: "todo", count: 4, enabled: true });
    expect(creationFormValues(schema, { status: null, count: 0, enabled: false })).toEqual({
      status: null,
      count: 0,
      enabled: false,
    });
  });
  it("selects a real status in the initial project without changing the saved schema", () => {
    expect(creationFormValues(schema, { project: "p1" }).status).toBe("state-p1");
    expect(schema.defaults?.status).toBe("todo");
    expect(creationFormValues(schema, { project: "p1", status: "chosen" }).status).toBe("chosen");
  });
  it("reapplies the configured default only after changing its parent scope", () => {
    expect(
      changedCreationScope(schema, { project: "p1", status: "state-p1" }, { project: "p2", status: null }).status
    ).toBe("state-p2");
    expect(
      changedCreationScope(schema, { project: "p1", status: "state-p1" }, { project: null, status: null }).status
    ).toBe("todo");
    const cleared = { project: "p1", status: null };
    expect(changedCreationScope(schema, { project: "p1", status: "state-p1" }, cleared)).toBe(cleared);
    expect(changedCreationScope(schema, { project: "p1" }, { project: "p2", status: "chosen" }).status).toBe("chosen");
    expect(changedCreationScope(schema, { project: "p1" }, { project: "invisible", status: null }).status).toBeNull();
  });
});
