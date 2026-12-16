import type { ReactNode, RefObject } from "react";
import { useId } from "react";
import { Search, Send, Square, X } from "lucide-react";
import { Button } from "../components";
import { toFa } from "../utils";

export function AssistantComposer({
  value,
  onChange,
  onSubmit,
  pending,
  onCancel,
  inputRef,
  personal = false,
  compact = false,
  footer,
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  pending: boolean;
  onCancel?: () => void;
  inputRef?: RefObject<HTMLTextAreaElement | null>;
  personal?: boolean;
  compact?: boolean;
  footer?: ReactNode;
}) {
  const widgetId = useId();
  const id = compact ? `assistant-widget-question-${widgetId}` : "assistant-question-input";
  return (
    <form
      className={`assistant-composer ${compact ? "assistant-widget-composer" : "assistant-form"}`}
      onSubmit={(event) => {
        event.preventDefault();
        if (!pending && value.trim()) onSubmit();
      }}
      aria-busy={pending}
    >
      <div className="assistant-composer-heading">
        <span className="assistant-composer-icon">
          <Search size={18} aria-hidden="true" />
        </span>
        <div>
          <label htmlFor={id}>{compact ? "از جست و جوی هوشمند بپرسید" : "دنبال چه اطلاعاتی هستید؟"}</label>
          {!compact && (
            <p id={`${id}-hint`}>
              {personal
                ? "کارها، مهلت‌ها و اقدام‌های مربوط به خودتان را پیگیری کنید."
                : "موضوع را با زبان خودتان بنویسید؛ مثلاً کارهای عقب‌افتاده یا گزارش امروز."}
            </p>
          )}
        </div>
        {Boolean(value) && (
          <button
            className="assistant-composer-clear"
            type="button"
            aria-label="پاک کردن پرسش"
            onClick={() => {
              onChange("");
              inputRef?.current?.focus();
            }}
          >
            <X size={16} aria-hidden="true" />
          </button>
        )}
      </div>
      <textarea
        id={id}
        ref={inputRef}
        value={value}
        maxLength={1000}
        rows={compact ? 2 : 3}
        aria-label={compact ? "پرسش از جست و جوی هوشمند در ویجت" : undefined}
        aria-describedby={compact ? undefined : `${id}-hint`}
        placeholder={compact ? "پرسش خود را اینجا بنویسید…" : "مثلاً کدام کارهای من نزدیک موعد هستند؟"}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
            event.preventDefault();
            if (!pending && value.trim()) onSubmit();
          }
        }}
      />
      <div className="assistant-composer-footer">
        <div className="assistant-composer-meta">
          {footer || (
            <small>
              <kbd>Ctrl</kbd> + <kbd>Enter</kbd> برای ارسال
            </small>
          )}
          <span>{toFa(value.length)} / ۱۰۰۰</span>
        </div>
        {pending && onCancel ? (
          <Button icon={Square} variant="secondary" onClick={onCancel}>
            توقف
          </Button>
        ) : (
          <Button icon={Send} type="submit" disabled={pending || !value.trim()}>
            {compact ? "ارسال" : "جست‌وجو"}
          </Button>
        )}
      </div>
    </form>
  );
}
