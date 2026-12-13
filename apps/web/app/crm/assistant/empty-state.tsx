import { ArrowUpLeft, PencilLine, SearchX } from "lucide-react";
import type { Capability } from "./api";

export const isEmptyAnswer = (status: string) => ["no_data", "unsupported", "clarification_required"].includes(status);

export function AssistantEmptyState({
  status,
  message,
  suggestions = [],
  onChoose,
  onEdit,
  compact = false,
}: {
  status: string;
  message: string;
  suggestions?: Capability[];
  onChoose: (text: string) => void;
  onEdit?: () => void;
  compact?: boolean;
}) {
  const noData = status === "no_data";
  return (
    <section className={`assistant-empty-state${compact ? " is-compact" : ""}`} aria-label="راهنمای ادامهٔ جست‌وجو">
      <span className="assistant-empty-icon">
        <SearchX size={compact ? 21 : 26} aria-hidden="true" />
      </span>
      <div className="assistant-empty-copy">
        <strong role="status">{noData ? "نتیجه‌ای برای این پرسش پیدا نشد" : "پرسش را کمی دقیق‌تر بنویسید"}</strong>
        <p>{message}</p>
        <small>
          {noData
            ? "ممکن است در بازه یا فیلتر انتخاب‌شده، اطلاعات قابل مشاهده‌ای وجود نداشته باشد."
            : "موضوع و بازهٔ زمانی را مشخص کنید یا یکی از پرسش‌های پیشنهادی را انتخاب کنید."}
        </small>
      </div>
      {onEdit && (
        <button className="assistant-empty-edit" type="button" onClick={onEdit}>
          <PencilLine size={15} aria-hidden="true" />
          ویرایش پرسش
        </button>
      )}
      {suggestions.some((item) => item.examples.length) && (
        <div className="assistant-empty-options">
          <span>برای شروع دوباره</span>
          {suggestions
            .filter((item) => item.examples.length)
            .slice(0, 3)
            .map((item) => (
              <button type="button" key={item.intent} onClick={() => onChoose(item.examples[0])}>
                <span>{item.title}</span>
                <ArrowUpLeft size={15} aria-hidden="true" />
              </button>
            ))}
        </div>
      )}
    </section>
  );
}
