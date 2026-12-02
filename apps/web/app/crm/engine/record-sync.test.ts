import { describe, expect, it } from "vitest";
import type { EntityFormSchema } from "@plane/ui";
import { reconcileReadonlyFields } from "./record-sync";

const schema: EntityFormSchema = {
  entity: "ticket",
  title: "Ticket",
  schema_version: 1,
  layout: { tabs: [], sections: [] },
  fields: [
    {
      id: "receiver",
      code: "assignee",
      title: "Receiver",
      kind: "user",
      config: { readonly: true },
      binding: { field: "assignee" },
      is_active: true,
    },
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

describe("referral updates in an open ticket form", () => {
  it("updates the receiver without losing an unfinished edit or treating the referral as a local edit", () => {
    const baseline = { title: "Original", assignee: "old" };
    const values = { title: "Unfinished local edit", assignee: "old" };
    const result = reconcileReadonlyFields(schema, values, baseline, { title: "Original", assignee: "new" });
    expect(result.values).toEqual({ title: "Unfinished local edit", assignee: "new" });
    expect(result.baseline).toEqual({ title: "Original", assignee: "new" });
    expect(values.assignee).toBe("old");
    expect(baseline.assignee).toBe("old");
  });
  it("clears an outdated receiver and leaves unchanged state objects intact", () => {
    const values = { assignee: "old", title: "Draft" };
    const result = reconcileReadonlyFields(schema, values, values, { assignee: null });
    expect(result.values.assignee).toBeNull();
    const unchanged = reconcileReadonlyFields(schema, result.values, result.baseline, { assignee: null });
    expect(unchanged.values).toBe(result.values);
    expect(unchanged.baseline).toBe(result.baseline);
  });
});
