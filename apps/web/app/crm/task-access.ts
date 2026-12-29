import type { Issue, Project } from "./types";

export function canTransferIssue(
  _issue: Issue,
  _userId: string | undefined,
  _can: (code: string) => boolean,
  _projects: Project[]
) {
  // Existing tickets move only through the referral action.
  return false;
}

export function canChangeIssueStatus(issue: Issue, userId: string | undefined, can: (code: string) => boolean) {
  const assigned = Boolean(
    userId && (issue.assignee?.id === userId || issue.assignees?.some((user) => user.id === userId))
  );
  return can("Issue.Status.Edit") && (can("Issue.Edit") || assigned);
}

export function isReceivedIssue(issue: Issue, userId: string | undefined) {
  return Boolean(userId && issue.assignee?.id === userId && issue.senderId !== userId);
}

export function isCurrentReceivedIssue(issue: Issue, userId: string | undefined) {
  return isReceivedIssue(issue, userId) && issue.status !== "Done" && !issue.archived;
}

export function isPersonalHistoryIssue(issue: Issue, userId: string | undefined) {
  return Boolean(userId && (issue.wasAssignedToMe || issue.assignee?.id === userId));
}
