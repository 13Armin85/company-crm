import { useMemo, useState } from "react";
import { ArrowUpLeft, Search, SearchX, X } from "lucide-react";
import type { Capability } from "./api";

const groups = [
  ["all", "همه"],
  ["tickets", "کارها"],
  ["projects", "پروژه‌ها"],
  ["daily", "گزارش روزانه"],
  ["people", "تیم و سازمان"],
  ["customers", "مشتری و پشتیبانی"],
  ["workflow", "گردش‌کار"],
  ["other", "سایر"],
] as const;
const normalized = (text: string) =>
  text
    .replace(/[يى]/g, "ی")
    .replace(/ك/g, "ک")
    .replace(/[\s\u200c]+/g, " ")
    .trim()
    .toLocaleLowerCase();
export function questionGroup(intent: string): string {
  const prefix = intent.split(".")[0];
  if (["tickets", "projects", "daily"].includes(prefix)) return prefix;
  if (["team", "org", "workload", "schedule", "leave", "calendar"].includes(prefix)) return "people";
  if (["customers", "contacts", "support", "portal", "quotes"].includes(prefix)) return "customers";
  if (["workflow", "routing", "extensions"].includes(prefix)) return "workflow";
  return "other";
}
export function filterQuestions(items: Capability[], group: string, search: string): Capability[] {
  const words = normalized(search).split(" ").filter(Boolean);
  return items.filter(
    (item) =>
      (group === "all" || questionGroup(item.intent) === group) &&
      words.every((word) => normalized([item.title, ...item.examples].join(" ")).includes(word))
  );
}
export function QuestionLibrary({
  items,
  disabled,
  onChoose,
  personal = false,
}: {
  items: Capability[];
  disabled: boolean;
  onChoose: (question: string) => void;
  personal?: boolean;
}) {
  const [search, setSearch] = useState("");
  const [group, setGroup] = useState("all");
  const visible = useMemo(() => filterQuestions(items, group, search), [items, group, search]);
  return (
    <section className="assistant-library" aria-label="فهرست پرسش‌ها">
      <div className="assistant-library-heading">
        <h2>{personal ? "از کارهای خودتان شروع کنید" : "موضوعی برای شروع"}</h2>
        <span>{items.length.toLocaleString("fa-IR")} پرسش</span>
      </div>
      <label className="assistant-library-search">
        <Search size={17} aria-hidden="true" />
        <input
          aria-label="جست‌وجو در پرسش‌ها"
          placeholder="جست‌وجوی موضوع یا سؤال…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        {Boolean(search) && (
          <button
            className="assistant-composer-clear"
            type="button"
            aria-label="پاک کردن جست‌وجوی پرسش‌ها"
            onClick={() => setSearch("")}
          >
            <X size={15} aria-hidden="true" />
          </button>
        )}
      </label>
      <div className="assistant-library-groups" role="group" aria-label="موضوع پرسش‌ها">
        {groups
          .filter(([key]) => key === "all" || items.some((item) => questionGroup(item.intent) === key))
          .map(([key, title]) => (
            <button type="button" key={key} aria-pressed={group === key} onClick={() => setGroup(key)}>
              {personal
                ? (
                    {
                      tickets: "کارهای من",
                      daily: "گزارش‌های من",
                      people: "برنامه و مرخصی من",
                      workflow: "اقدام‌های من",
                      other: "راهنمای من",
                    } as Record<string, string>
                  )[key] || title
                : title}
            </button>
          ))}
      </div>
      <div className="assistant-library-results" role="status">
        {visible.length.toLocaleString("fa-IR")} پرسش در این فهرست
      </div>
      {visible.length > 0 && (
        <ol className="assistant-question-list">
          {visible.map((item, index) => (
            <li key={item.intent}>
              <button
                type="button"
                disabled={disabled || !item.examples.length}
                onClick={() => onChoose(item.examples[0])}
              >
                <span className="assistant-question-index" aria-hidden="true">
                  {(index + 1).toLocaleString("fa-IR")}
                </span>
                <span>
                  <strong>{item.title}</strong>
                  <small>{item.examples[0]}</small>
                </span>
                <ArrowUpLeft size={17} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ol>
      )}
      {!visible.length && (
        <div className="assistant-library-empty">
          <SearchX size={23} aria-hidden="true" />
          <strong>پرسش مشابهی پیدا نشد</strong>
          <p>با یک کلمهٔ کوتاه‌تر جست‌وجو کنید یا پرسش خودتان را از جست و جوی هوشمند بپرسید.</p>
          <button
            type="button"
            onClick={() => {
              setSearch("");
              setGroup("all");
            }}
          >
            نمایش همهٔ پرسش‌ها
          </button>
        </div>
      )}
      <p className="assistant-library-hint">یک پرسش را انتخاب کنید و قبل از ارسال، به دلخواه ویرایش کنید.</p>
    </section>
  );
}
