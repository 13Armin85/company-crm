import { describe, expect, it } from "vitest";
import { mapIssue } from "./mappers";

describe("project ticket mapping", () => {
  it("keeps the server's state and color when the project state list is not accessible", () => {
    const issue = mapIssue(
      {
        id: "ticket-1",
        name: "Managed ticket",
        state_detail: { id: "state-1", name: "In Progress", group: "started", color: "#3366cc" },
      },
      "project-1"
    );
    expect(issue.status).toBe("In Progress");
    expect(issue.stateId).toBe("state-1");
    expect(issue.statusColor).toBe("#3366cc");
  });
});
