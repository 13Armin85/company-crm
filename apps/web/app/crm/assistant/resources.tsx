import { useId } from "react";
import type { ReactNode } from "react";
import { Bookmark, ListFilter, Sparkles } from "lucide-react";

const tabs = [
  { id: "questions", title: "پرسش‌ها", icon: ListFilter },
  { id: "suggestions", title: "پیشنهادها", icon: Sparkles },
  { id: "saved", title: "ذخیره‌شده‌ها", icon: Bookmark },
] as const;
export type ResourceTab = (typeof tabs)[number]["id"];

export function AssistantResources({
  active,
  onChange,
  questions,
  suggestions,
  saved,
}: {
  active: ResourceTab;
  onChange: (tab: ResourceTab) => void;
  questions: ReactNode;
  suggestions: ReactNode;
  saved: ReactNode;
}) {
  const id = useId();
  const content = { questions, suggestions, saved };
  return (
    <aside className="assistant-topics" aria-label="راهنمای جست و جوی هوشمند">
      <div className="assistant-resource-tabs" role="tablist" aria-label="منابع جست و جوی هوشمند">
        {tabs.map(({ id: tab, title, icon: Icon }, index) => (
          <button
            key={tab}
            id={`${id}-${tab}-tab`}
            type="button"
            role="tab"
            aria-selected={active === tab}
            aria-controls={`${id}-${tab}-panel`}
            tabIndex={active === tab ? 0 : -1}
            onClick={() => onChange(tab)}
            onKeyDown={(event) => {
              const next =
                event.key === "Home"
                  ? 0
                  : event.key === "End"
                    ? tabs.length - 1
                    : event.key === "ArrowLeft"
                      ? (index + 1) % tabs.length
                      : event.key === "ArrowRight"
                        ? (index + tabs.length - 1) % tabs.length
                        : undefined;
              if (next === undefined) return;
              event.preventDefault();
              onChange(tabs[next].id);
              document.getElementById(`${id}-${tabs[next].id}-tab`)?.focus();
            }}
          >
            <Icon size={15} aria-hidden="true" />
            {title}
          </button>
        ))}
      </div>
      {tabs.map(({ id: tab }) => (
        <div
          key={tab}
          id={`${id}-${tab}-panel`}
          className={`assistant-resource-panel is-${tab}`}
          role="tabpanel"
          aria-labelledby={`${id}-${tab}-tab`}
          hidden={active !== tab}
          tabIndex={0}
        >
          {content[tab]}
        </div>
      ))}
    </aside>
  );
}
