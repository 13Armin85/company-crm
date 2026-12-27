import { emptyIssueFilters } from "./filter-rules";
import type { IssueFilters } from "./filter-rules";
import type { ColumnSelections } from "./engine/table-column-filter";
import { parseDateOnly } from "@plane/ui";
import { WORK_LIST_TABS } from "./work-list-tabs";

export const workFilterKey = (workspace: string, user: string, personal: boolean) =>
  `crm:work-filters:v1:${encodeURIComponent(workspace)}:${encodeURIComponent(user)}:${personal ? "mine" : "all"}`;
const urlKeys = ["ticket_types", "work_group", "dashboard_filter", "view", "desk_tab", "tab"];
export const savedFilterUrl = (params: URLSearchParams) => {
  const result = new URLSearchParams();
  for (const key of urlKeys) if (params.has(key)) result.set(key, params.get(key)!);
  return result.toString();
};
export interface WorkFilterPreferences {
  query: string;
  filters: IssueFilters;
  columnFilters: ColumnSelections;
  tab: string;
  view: "list" | "board";
  url: string;
}
const strings = (value: unknown): string[] =>
  Array.isArray(value)
    ? [...new Set(value.filter((item): item is string => typeof item === "string" && item.length <= 500))].slice(0, 500)
    : [];
const validDay = (value: unknown) => (typeof value === "string" && parseDateOnly(value) ? value : "");
export function readWorkFilters(key: string): WorkFilterPreferences {
  const defaults: WorkFilterPreferences = {
    query: "",
    filters: emptyIssueFilters(),
    columnFilters: {},
    tab: "all",
    view: "list",
    url: "",
  };
  try {
    const raw = JSON.parse(localStorage.getItem(key) || "null");
    if (!raw || typeof raw !== "object") return defaults;
    const filters = raw.filters && typeof raw.filters === "object" ? raw.filters : {};
    let dueFrom = validDay(filters.dueFrom),
      dueTo = validDay(filters.dueTo);
    if (dueFrom && dueTo && dueFrom > dueTo) {
      dueFrom = "";
      dueTo = "";
    }
    return {
      query: typeof raw.query === "string" ? raw.query.slice(0, 500) : "",
      tab:
        WORK_LIST_TABS.some((tab) => tab.id === raw.tab) ||
        ["done", "history", "mine", "sent", "received", "waiting_customer"].includes(raw.tab)
          ? raw.tab
          : "all",
      view: raw.view === "board" ? "board" : "list",
      url: typeof raw.url === "string" ? savedFilterUrl(new URLSearchParams(raw.url)) : "",
      filters: {
        statuses: strings(filters.statuses),
        priorities: strings(filters.priorities).filter((value): value is IssueFilters["priorities"][number] =>
          ["Urgent", "High", "Medium", "Low", "None"].includes(value)
        ),
        projectIds: strings(filters.projectIds),
        assigneeIds: strings(filters.assigneeIds),
        deadline: ["all", "with-date", "overdue", "today", "upcoming", "no-date"].includes(filters.deadline)
          ? filters.deadline
          : "all",
        dueFrom,
        dueTo,
      },
      columnFilters: Object.fromEntries(
        Object.entries(raw.columnFilters && typeof raw.columnFilters === "object" ? raw.columnFilters : {})
          .filter(
            ([field]) =>
              [
                "title",
                "reference",
                "project",
                "ticket_type",
                "status",
                "priority",
                "deadline",
                "assignee",
                "creator",
                "created",
                "end",
              ].includes(field) || /^engine:[a-zA-Z0-9_-]{1,120}$/.test(field)
          )
          .map(([field, values]) => [field, strings(values)])
      ),
    };
  } catch {
    return defaults;
  }
}
export function saveWorkFilters(key: string, value: WorkFilterPreferences) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* Storage blocked/full: retain in-memory filters. */
  }
}
