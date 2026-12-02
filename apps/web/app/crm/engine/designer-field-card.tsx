import {
  CalendarDays,
  CheckSquare,
  ChevronDown,
  Hash,
  Link2,
  LockKeyhole,
  Paperclip,
  TextCursorInput,
  UserRound,
} from "lucide-react";
import type { FieldKind } from "@plane/ui";

export function DesignerFieldCard({
  title,
  kind = "short_text",
  required = false,
  locked = false,
}: {
  title: string;
  kind?: FieldKind;
  required?: boolean;
  locked?: boolean;
}) {
  const Icon = ["user", "role", "unit"].includes(kind)
    ? UserRound
    : ["date", "datetime", "date_range", "time"].includes(kind)
      ? CalendarDays
      : ["integer", "decimal", "money", "percent", "rating", "computed"].includes(kind)
        ? Hash
        : kind === "file"
          ? Paperclip
          : kind === "relation"
            ? Link2
            : ["checkbox", "boolean"].includes(kind)
              ? CheckSquare
              : TextCursorInput;
  const choice = ["select", "multi_select", "user", "role", "unit", "relation", "tags"].includes(kind);
  return (
    <span className="designer-field-card">
      <span className="designer-field-title">
        <span className="crm-truncate">{title}</span>
        {required && <b aria-label="اجباری">*</b>}
        {locked && <LockKeyhole size={12} aria-label="فیلد هسته‌ای" />}
      </span>
      <span
        className={`designer-field-control${kind === "long_text" || kind === "rich_text" ? " is-multiline" : ""}`}
        aria-hidden="true"
      >
        <Icon size={16} />
        <span>{choice ? "انتخاب کنید…" : ["checkbox", "boolean"].includes(kind) ? "بله / خیر" : "پاسخ کاربر…"}</span>
        {choice && <ChevronDown size={13} />}
      </span>
    </span>
  );
}
