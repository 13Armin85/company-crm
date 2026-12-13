import { useAssistantSummary } from "./api";
import { toFa } from "../utils";

export function AssistantSuggestions({
  onAsk,
  compact = false,
  enabled = true,
}: {
  onAsk: (question: string) => void;
  compact?: boolean;
  enabled?: boolean;
}) {
  const result = useAssistantSummary(enabled);
  const personal = result.data?.mode === "personal";
  const available = (result.data?.metrics || []).filter(
    (item) => item.status === "ok" && typeof item.value === "number" && item.value > 0
  );
  const metrics = [
    ...available.filter((item) => item.severity === "high"),
    ...available.filter((item) => item.severity !== "high"),
  ].slice(0, compact ? 3 : 6);
  return (
    <section
      className={`assistant-live-suggestions${compact ? " is-compact" : ""}`}
      aria-label={personal ? "پیگیری‌های شخصی من" : "پیشنهاد برای بهبود سازمان"}
    >
      <h3>{personal ? "نیازمند پیگیری من" : "پیشنهاد برای بهبود"}</h3>
      <p>{personal ? "موعدها، اقدام‌ها و موارد مربوط به خودتان" : "بر اساس داده‌های قابل مشاهدهٔ شما"}</p>
      {result.isPending ? (
        <p role="status">در حال بررسی داده‌های قابل مشاهده…</p>
      ) : result.isError ? (
        <button type="button" onClick={() => void result.refetch()}>
          بررسی دوبارهٔ پیشنهادها
        </button>
      ) : metrics.length ? (
        <ul>
          {metrics.map((item) => (
            <li key={item.key}>
              <button type="button" onClick={() => item.question && onAsk(item.question)}>
                <strong>
                  {item.label}{" "}
                  <b>
                    {toFa(item.value ?? 0)} {item.unit}
                  </b>
                </strong>
                <span>{item.action}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : result.data?.metrics.some((item) => item.status !== "ok") ? (
        <p>
          برخی شاخص‌ها قابل محاسبه نبودند.{" "}
          <button type="button" onClick={() => void result.refetch()}>
            بررسی دوباره
          </button>
        </p>
      ) : (
        <p>در بررسی فعلی، مورد نیازمند اقدامی در این شاخص‌ها پیدا نشد.</p>
      )}
    </section>
  );
}
