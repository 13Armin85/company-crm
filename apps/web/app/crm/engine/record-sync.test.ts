import { describe, expect, it } from "vitest";
import type { EntityFormSchema } from "@plane/ui";
import { reconcileReadonlyFields, recordChanges, mergeRecordChanges } from "./record-sync";

describe("record edit intent", () => {
  it("keeps a description-only edit separate from a newer server status", () => {
    const baseline = { status: "todo", description: "before" };
    const local = { ...baseline, description: "my edit" };
    const server = { status: "in_progress", description: "before", assignee: "new" };
    expect(recordChanges(local, baseline)).toEqual({ description: "my edit" });
    expect(mergeRecordChanges(local, baseline, server)).toEqual({ ...server, description: "my edit" });
    expect(local.status).toBe("todo");
  });
  it("retains explicit local decisions and clear/false/zero values during an acknowledged merge", () => {
    const baseline = { status: "todo", owner: "old", count: 2, checked: true };
    const local = { status: "queued", count: 0, checked: false };
    expect(recordChanges(local, baseline)).toEqual({ status: "queued", owner: null, count: 0, checked: false });
    expect(mergeRecordChanges(local, baseline, { ...baseline, untouched: "fresh" })).toEqual({
      ...local,
      owner: null,
      untouched: "fresh",
    });
  });
});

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
