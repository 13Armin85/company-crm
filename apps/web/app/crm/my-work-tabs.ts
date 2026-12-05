export const MY_WORK_TABS = [
  { id: "in_progress", label: "در حال انجام" },
  { id: "history", label: "همه" },
  { id: "mine", label: "من" },
  { id: "referred", label: "ارجاع‌شده توسط من" },
  { id: "overdue", label: "عقب‌افتاده" },
  { id: "done", label: "بسته‌شده" },
] as const;

export type MyWorkTab = (typeof MY_WORK_TABS)[number]["id"];

export function myWorkTab(value: string | null): MyWorkTab {
  if (value === "all") return "history";
  if (MY_WORK_TABS.some((tab) => tab.id === value)) return value as MyWorkTab;
  if (value === "today") return "overdue";
  if (value === "upcoming") return "mine";
  return "in_progress";
}
