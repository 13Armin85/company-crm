import { useCallback, useId, useState } from "react";
import type { RefCallback } from "react";
import { useStableOptionsPanel } from "../hooks/use-stable-options-panel";
import { ErrorNotice } from "../error-notice";
import { Combobox, ComboboxButton, ComboboxInput, ComboboxOption, ComboboxOptions } from "@headlessui/react";
import { Check, ChevronDown } from "lucide-react";

export const normalizePersianSearch = (text: string) =>
  text
    .toLowerCase()
    .replace(/ي|ى/g, "ی")
    .replace(/ك/g, "ک")
    .replace(/[۰-۹٠-٩]/g, (digit) => String(digit.charCodeAt(0) & 15))
    .replace(/[\s\u200c\u200d]+/g, "")
    .trim();

export function SearchableSelect({
  value,
  onChange,
  options,
  label,
  placeholder = "انتخاب…",
  disabled = false,
  loading = false,
  error,
  id,
  wrapOptions = true,
  optionClassName = "",
  selectedLabel,
  containedOptions = false,
  showLabel = false,
  optionsPlacement = "bottom start",
  optionsRef,
}: {
  value: string;
  onChange: (value: string) => void;
  options: { id: string; title: string; description?: string; disabled?: boolean }[];
  label: string;
  placeholder?: string;
  disabled?: boolean;
  loading?: boolean;
  error?: string;
  id?: string;
  wrapOptions?: boolean;
  optionClassName?: string;
  selectedLabel?: string;
  containedOptions?: boolean;
  showLabel?: boolean;
  optionsPlacement?: "bottom start" | "top start";
  optionsRef?: RefCallback<HTMLDivElement>;
}) {
  const [query, setQuery] = useState("");
  const panelRef = useStableOptionsPanel(Math.min(280, Math.max(60, options.length * 42 + 20)));
  const setOptionsPanel = useCallback(
    (element: HTMLDivElement | null) => {
      if (!containedOptions) panelRef(element);
      return optionsRef?.(element);
    },
    [containedOptions, optionsRef, panelRef]
  );
  const generatedId = useId();
  const inputId = id || generatedId;
  const filtered = options.filter((option) =>
    normalizePersianSearch(`${option.title} ${option.description ?? ""}`).includes(normalizePersianSearch(query))
  );
  const visibleOptions: typeof options = filtered.length
    ? filtered
    : [{ id: "\u0000empty", title: "نتیجه‌ای یافت نشد.", disabled: true }];
  const visibleById = new Map(visibleOptions.map((option) => [option.id, option]));
  return (
    <div
      className="searchable-select"
      data-transfer-field={optionClassName === "member-transfer-options" ? "" : undefined}
    >
      {showLabel && <label htmlFor={inputId}>{label}</label>}
      <Combobox
        immediate
        value={value}
        onChange={(next: string | null) => {
          if (next !== null) onChange(next);
        }}
        disabled={disabled || loading}
        onClose={() => setQuery("")}
        virtual={{
          options: visibleOptions.map((option) => option.id),
          disabled: (optionId) => Boolean(visibleById.get(optionId)?.disabled),
        }}
      >
        <div className="selector-input-row">
          <ComboboxInput
            defaultValue={selectedLabel}
            id={inputId}
            aria-label={label}
            aria-invalid={Boolean(error)}
            placeholder={loading ? "در حال دریافت…" : placeholder}
            displayValue={(current: string) =>
              options.find((option) => option.id === current)?.title ?? selectedLabel ?? ""
            }
            onChange={(event) => setQuery(event.target.value)}
          />
          <ComboboxButton type="button" aria-label={`باز کردن ${label}`}>
            <ChevronDown className="selector-chevron" size={16} strokeWidth={2.2} aria-hidden="true" />
          </ComboboxButton>
        </div>
        <ComboboxOptions
          ref={setOptionsPanel}
          data-transfer-options={optionClassName === "member-transfer-options" ? "" : undefined}
          className={`selector-panel selector-single-options${containedOptions ? "" : " stable-options-panel"}${wrapOptions ? "" : " selector-single-options-nowrap"}${containedOptions ? " selector-single-options-contained" : ""} ${optionClassName}`}
          anchor={containedOptions ? undefined : { to: optionsPlacement, gap: 6, padding: 12 }}
          portal={!containedOptions}
          modal={false}
          dir="rtl"
        >
          {({ option: optionId }: { option: string }) => {
            const option = visibleById.get(optionId);
            if (!option)
              return <ComboboxOption value={optionId || "\u0000stale"} disabled className="selector-single-option" />;
            return (
              <ComboboxOption
                key={option.id}
                value={option.id}
                disabled={option.disabled}
                className="selector-single-option"
              >
                {filtered.length ? (
                  <>
                    <span className="selector-option-text">
                      {option.title}
                      {option.disabled && " (غیرفعال)"}
                      {option.description && <small dir="auto">{option.description}</small>}
                    </span>
                    {option.id === value && (
                      <Check className="selector-option-check" size={15} strokeWidth={2.4} aria-hidden="true" />
                    )}
                  </>
                ) : (
                  <p role="status">{option.title}</p>
                )}
              </ComboboxOption>
            );
          }}
        </ComboboxOptions>
      </Combobox>
      <ErrorNotice message={error} />
    </div>
  );
}
