import type { ProjectState, Status } from "./types";
import { statusFa } from "./utils";
import { WORK_STATUS_LABELS } from "./work-statuses";

export function projectStateForStatus(states: ProjectState[], status: Status, nativeValue?: string) {
  if (!nativeValue) return states.find((state) => state.status === status);
  const exact = states.find((state) => state.id === nativeValue);
  if (exact) return exact;
  return (
    states.find((state) => state.semanticCode === nativeValue) ??
    states.find(
      (state) =>
        !state.semanticCode &&
        WORK_STATUS_LABELS[nativeValue] &&
        stateTitleKey(state.name) === stateTitleKey(WORK_STATUS_LABELS[nativeValue])
    )
  );
}

export const stateTitleKey = (value: unknown) =>
  stateNameFa(value)
    .replace(/[\s\u200c\u200d]+/gu, " ")
    .trim();

/** Keep persisted state names and group keys intact; translate only their labels. */
export function stateNameFa(name: unknown): string {
  const label = String(name ?? "").trim();
  if (WORK_STATUS_LABELS[label]) return WORK_STATUS_LABELS[label];
  const normalized = label.replaceAll("_", " ");
  if (/^backlog$/i.test(normalized)) return "در صف انجام";
  if (/^(?:cancelled|canceled|cancceled)$/i.test(normalized)) return "غیر قابل انجام";
  if (/^(?:unstarted|to[\s-]?do)$/i.test(normalized)) return "باز";
  if (/^(?:started|in[\s-]?progress)$/i.test(normalized)) return "در حال انجام";
  if (/^(?:in[\s-]?)?review$/i.test(normalized)) return "در دست بررسی";
  if (/^(?:done|completed)$/i.test(normalized)) return "انجام شده";
  if (/^blocked$/i.test(normalized)) return "منتظر جواب";
  return label;
}

/** Work lists never expose an untranslated status title. */
export function statusDisplayFa(name: unknown, status: Status): string {
  const translated = stateNameFa(name);
  return translated || statusFa[status];
}

export function issueStatusFromState(group: unknown, name: unknown): Status {
  const category = String(group ?? "")
    .trim()
    .toLowerCase();
  const label = String(name ?? "");
  const review = /review|بازبینی|در دست بررسی/i.test(label);
  if (category === "backlog" || category === "unstarted") return "Todo";
  if (category === "started") return review ? "Review" : "In Progress";
  if (category === "completed") return "Done";
  // Ticket 5 (ن۶): cancelled closes the ticket — it belongs to the "done" category.
  if (category === "cancelled") return "Done";
  if (review) return "Review";
  if (/\b(?:unstarted|backlog|todo)\b|برای انجام|انجام[‌\s]*نشده/i.test(label)) return "Todo";
  if (/\b(?:started|progress)\b|فعال|جریان/i.test(label)) return "In Progress";
  if (/\b(?:completed|done)\b|تمام|تکمیل|انجام[‌\s]*شده/i.test(label)) return "Done";
  if (/\b(?:cancelled|canceled|cancceled|blocked)\b|مسدود|لغو/i.test(label)) return "Blocked";
  return "Todo";
}
