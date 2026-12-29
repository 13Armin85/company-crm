import { stateTitleKey } from "./issue-status";
import { WORK_STATUS_LABELS } from "./work-statuses";

export const KANBAN_STATUS_CODES = [
  "todo",
  "queued",
  "in_progress",
  "done",
  "merged",
  "testing",
  "test_passed",
  "test_failed",
  "review",
  "analysis",
  "initial_review",
  "not_bug",
  "blocked",
  "duplicate",
  "impossible",
  "closed",
] as const;
export type KanbanStatusCode = (typeof KANBAN_STATUS_CODES)[number];

/** Use the actual workflow state, rather than broad UI groups shared by other statuses. */
export function kanbanStatusCode(value: unknown): KanbanStatusCode | undefined {
  const title = stateTitleKey(value);
  return KANBAN_STATUS_CODES.find((code) => stateTitleKey(WORK_STATUS_LABELS[code]) === title);
}
