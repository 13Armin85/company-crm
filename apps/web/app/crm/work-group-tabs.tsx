export const WORK_GROUPS = [
  { id: "tickets", label: "تیکت‌ها" },
  { id: "administrative", label: "کارهای اداری" },
] as const;

export type WorkGroup = (typeof WORK_GROUPS)[number]["id"];

export function selectedWorkGroup(params: URLSearchParams): WorkGroup {
  return params.get("work_group") === "administrative" ? "administrative" : "tickets";
}

export function WorkGroupTabs({
  value,
  onChange,
  panelId,
}: {
  value: WorkGroup;
  onChange: (group: WorkGroup) => void;
  panelId: string;
}) {
  return (
    <div className="work-group-tabs" role="tablist" aria-label="نوع کارها" aria-orientation="horizontal">
      {WORK_GROUPS.map((group, index) => (
        <button
          key={group.id}
          id={`${panelId}-${group.id}`}
          type="button"
          role="tab"
          aria-selected={value === group.id}
          aria-controls={panelId}
          tabIndex={value === group.id ? 0 : -1}
          onClick={() => onChange(group.id)}
          onKeyDown={(event) => {
            const next =
              event.key === "Home"
                ? 0
                : event.key === "End"
                  ? 1
                  : event.key === "ArrowLeft" || event.key === "ArrowRight"
                    ? (index + 1) % WORK_GROUPS.length
                    : null;
            if (next === null) return;
            event.preventDefault();
            onChange(WORK_GROUPS[next].id);
            const buttons = event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]');
            buttons?.[next]?.focus();
          }}
        >
          {group.label}
        </button>
      ))}
    </div>
  );
}
