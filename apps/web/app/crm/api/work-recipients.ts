import type { Issue, Member } from "../types";
import { mapMember } from "./member-mapper";

/** Preserve every current recipient while keeping the legacy primary receiver compatible. */
export function mapWorkRecipients(item: Record<string, unknown>, members: Member[]): Member[] {
  const details = Array.isArray(item.assignee_details)
    ? item.assignee_details
    : Array.isArray(item.assignees)
      ? item.assignees
      : undefined;
  const raw =
    details ??
    (Array.isArray(item.assignee_ids)
      ? item.assignee_ids
      : item.assignee_detail
        ? [item.assignee_detail]
        : item.assignee_id
          ? [item.assignee_id]
          : []);
  const known = new Map(members.map((member) => [member.id, member]));
  const recipients = new Map<string, Member>();
  for (const entry of raw) {
    if (entry == null) continue;
    const member =
      typeof entry === "object"
        ? mapMember(entry as Record<string, unknown>)
        : (known.get(String(entry)) ?? mapMember({ id: String(entry), display_name: "نام گیرنده دریافت نشد" }));
    if (member.id && member.id !== "undefined") recipients.set(member.id, member);
  }
  return [...recipients.values()];
}

export function issueRecipients(issue: Pick<Issue, "assignee" | "assignees">): Member[] {
  return issue.assignees ?? (issue.assignee ? [issue.assignee] : []);
}
