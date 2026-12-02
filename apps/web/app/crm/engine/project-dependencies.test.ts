import { describe, expect, it } from "vitest";
import { changeFormValue } from "@plane/ui";
import type { EntityFormSchema } from "@plane/ui";

describe("adding a ticket's initial project", () => {
  it("preserves the locked receiver while resetting the editable project status", () => {
    const schema = {
      fields: [
        { code: "project", kind: "relation", config: {} },
        { code: "ticket_assignees", kind: "user", config: { depends_on: "project", multiple: true, readonly: true } },
        { code: "ticket_state", kind: "select", config: { depends_on: "project" } },
      ],
    } as EntityFormSchema;
    const original = { project: null, ticket_assignees: ["receiver"], ticket_state: "todo", title: "Keep me" };
    const next = changeFormValue(schema, original, "project", "project-1");
    expect(next.ticket_assignees).toEqual(["receiver"]);
    expect(next.ticket_state).toBeNull();
    expect(next.title).toBe("Keep me");
    expect(original.project).toBeNull();
  });
});
