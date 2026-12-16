import { describe, expect, it } from "vitest";
import { mapIssue, mapWorkspaceTask, mapMember } from "./mappers";
import { issueRecipients } from "./work-recipients";

describe("project ticket mapping", () => {
  it("keeps administrative project context without changing workspace action scope", () => {
    const item = mapWorkspaceTask({ id: "admin", project_context: { id: "chosen", name: "پروژه انتخابی" } }, []);
    expect(item.projectName).toBe("پروژه انتخابی");
    expect(item.scope).toBe("workspace");
    expect(item.projectId).toBeUndefined();
  });
  it.each(["project", "workspace"])(
    "keeps all %s recipients while preserving the original primary receiver",
    (scope) => {
      const recipients = [
        { id: "one", display_name: "گیرندهٔ اول" },
        { id: "two", display_name: "گیرندهٔ دوم" },
        { id: "three", first_name: "نام", last_name: "کامل", display_name: "" },
      ];
      const raw = {
        id: "work",
        assignee_details: recipients,
        assignees: ["one"],
        assignee_detail: recipients[0],
        assignee_id: "one",
      };
      const issue = scope === "project" ? mapIssue(raw, "project") : mapWorkspaceTask(raw, []);
      expect(issue.assignee?.id).toBe("one");
      expect(issueRecipients(issue).map((recipient) => recipient.id)).toEqual(["one", "two", "three"]);
      expect(issueRecipients(issue)[2].displayName).toBe("نام کامل");
      expect(issueRecipients({ assignee: mapMember(recipients[0]) })).toHaveLength(1);
      expect(issueRecipients({ assignee: mapMember(recipients[0]), assignees: [] })).toEqual([]);
    }
  );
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
