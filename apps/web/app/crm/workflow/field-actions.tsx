import { GripVertical, Plus, Trash2 } from "lucide-react";
import { SearchableSelect } from "@plane/ui";
import type { WorkflowFieldAction, WorkflowStep } from "../api/workflow";
import type { FieldDefinition, LookupOptionDefinition } from "../engine/api";
import { DefaultValueEditor } from "../engine/default-value-editor";
import { ConditionEditor } from "../engine/rule-editors";
import { Button } from "../components";
import { browserId } from "../browser-id";

const numeric = new Set(["integer", "decimal", "money", "percent", "rating"]);
const locked = new Set([
  "id",
  "number",
  "sequence_id",
  "workspace_id",
  "created_by",
  "created_by_id",
  "created_at",
  "updated_at",
  "updated_by_id",
  "revision",
  "deleted_at",
  "recorded_work",
]);
const modes: Record<WorkflowFieldAction["mode"], string> = {
  constant: "مقدار ثابت",
  actor: "کاربر جاری",
  assignee: "مسئول مرحله",
  creator: "سازندهٔ تیکت",
  copy: "کپی از فیلد دیگر",
  today: "تاریخ امروز",
  now: "زمان فعلی",
  clear: "خالی‌کردن",
  add: "جمع با مقدار ثابت",
  subtract: "کم‌کردن مقدار ثابت",
};

function availableModes(field?: FieldDefinition) {
  return Object.entries(modes)
    .filter(([mode]) => {
      if (["actor", "assignee", "creator"].includes(mode)) return field?.kind === "user";
      if (mode === "today") return field?.kind === "date";
      if (mode === "now") return ["date", "datetime", "time"].includes(field?.kind ?? "");
      if (mode === "add" || mode === "subtract") return numeric.has(field?.kind ?? "");
      return true;
    })
    .map(([id, title]) => ({ id, title }));
}

export function reorder<T>(rows: readonly T[], from: number, to: number) {
  if (from === to || from < 0 || from >= rows.length || to < 0 || to >= rows.length) return [...rows];
  const result = [...rows];
  const [moved] = result.splice(from, 1);
  result.splice(to, 0, moved);
  return result;
}

// Older definitions and simulation rows can repeat the same field or branch label.
export function keyedRows<T>(rows: readonly T[] | undefined, identity: (row: T) => string) {
  const counts = new Map<string, number>();
  return (rows ?? []).map((row, index) => {
    const name = identity(row);
    const occurrence = (counts.get(name) ?? 0) + 1;
    counts.set(name, occurrence);
    return { row, index, key: `${name}:${occurrence}` };
  });
}

export function OrderHandle({
  group,
  index,
  length,
  move,
  disabled,
}: {
  group: string;
  index: number;
  length: number;
  move: (from: number, to: number) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      className="plain-icon"
      draggable={!disabled}
      disabled={disabled}
      title="برای تغییر ترتیب بکشید یا از کلیدهای جهت بالا و پایین استفاده کنید"
      aria-label="تغییر ترتیب"
      onDragStart={(event) => {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData(group, String(index));
      }}
      onDragOver={(event) => {
        if (event.dataTransfer.types.includes(group)) event.preventDefault();
      }}
      onDrop={(event) => {
        const from = event.dataTransfer.getData(group);
        if (!from) return;
        event.preventDefault();
        move(Number(from), index);
      }}
      onKeyDown={(event) => {
        const to = index + (event.key === "ArrowUp" ? -1 : event.key === "ArrowDown" ? 1 : 0);
        if (to === index || to < 0 || to >= length) return;
        event.preventDefault();
        move(index, to);
      }}
    >
      <GripVertical size={18} aria-hidden="true" />
    </button>
  );
}

export function WorkflowFieldActions({
  step,
  fields,
  lookups,
  onChange,
  readOnly,
}: {
  step: WorkflowStep;
  fields: FieldDefinition[];
  lookups: LookupOptionDefinition[];
  onChange: (patch: Partial<WorkflowStep>) => void;
  readOnly: boolean;
}) {
  const actions = step.field_actions ?? [];
  const targets = fields.filter(
    (field) =>
      !field.code.startsWith("__") &&
      !locked.has(field.code) &&
      field.kind !== "computed" &&
      !field.config.auto_number &&
      !field.config.secret &&
      field.is_active !== false
  );
  const update = (index: number, patch: Partial<WorkflowFieldAction>) =>
    onChange({ field_actions: actions.map((action, i) => (i === index ? { ...action, ...patch } : action)) });
  return (
    <fieldset className="workflow-step-editor" disabled={readOnly}>
      <legend>اقدامات فیلدی</legend>
      {keyedRows(actions, (action) => action.id ?? `${action.phase}:${action.field}`).map(
        ({ row: action, index, key }) => {
          const field = fields.find((item) => item.code === action.field);
          const duplicate = actions
            .slice(0, index)
            .some((item) => item.field === action.field && item.phase === action.phase);
          const compatible = fields.filter(
            (item) =>
              item.code !== action.field &&
              !item.config.secret &&
              (item.kind === field?.kind || (numeric.has(item.kind) && numeric.has(field?.kind ?? "")))
          );
          return (
            <section key={key} className="workflow-field-action">
              <header className="workflow-toolbar">
                <OrderHandle
                  group="application/x-field-action"
                  index={index}
                  length={actions.length}
                  disabled={readOnly}
                  move={(from, to) => onChange({ field_actions: reorder(actions, from, to) })}
                />
                <strong>{field?.title || "فیلد مقصد"}</strong>
                <Button
                  type="button"
                  icon={Trash2}
                  variant="ghost"
                  onClick={() =>
                    onChange({
                      field_actions: actions.filter((_, i) => i !== index),
                    })
                  }
                >
                  حذف اقدام
                </Button>
              </header>
              <div className="workflow-row">
                <SearchableSelect
                  showLabel
                  label="فیلد مقصد"
                  value={action.field}
                  options={targets.map((item) => ({ id: item.code, title: item.title }))}
                  onChange={(code) =>
                    update(index, { field: code, mode: "constant", value: undefined, source: undefined })
                  }
                />
                <SearchableSelect
                  showLabel
                  label="زمان اجرا"
                  value={action.phase}
                  options={[
                    { id: "enter", title: "ورود به مرحله" },
                    { id: "exit", title: "خروج از مرحله" },
                  ]}
                  onChange={(phase) => update(index, { phase: phase as WorkflowFieldAction["phase"] })}
                />
                <SearchableSelect
                  showLabel
                  label="نوع مقداردهی"
                  value={action.mode}
                  options={availableModes(field)}
                  onChange={(mode) =>
                    update(index, { mode: mode as WorkflowFieldAction["mode"], value: undefined, source: undefined })
                  }
                />
              </div>
              {action.mode === "copy" && (
                <SearchableSelect
                  showLabel
                  label="فیلد مبدأ"
                  value={action.source ?? ""}
                  options={compatible.map((item) => ({ id: item.code, title: item.title }))}
                  onChange={(source) => update(index, { source })}
                />
              )}
              {field?.choices && action.mode === "constant" ? (
                <SearchableSelect
                  showLabel
                  label="مقدار اقدام"
                  value={typeof action.value === "string" ? action.value : ""}
                  options={field.choices}
                  onChange={(value) => update(index, { value })}
                />
              ) : (
                field &&
                ["constant", "add", "subtract"].includes(action.mode) && (
                  <DefaultValueEditor
                    field={field}
                    value={action.value}
                    label="مقدار اقدام"
                    onChange={(value) => update(index, { value })}
                  />
                )
              )}
              {duplicate && (
                <p className="workflow-muted">این فیلد در همین زمان قبلاً مقداردهی شده است. مقدار آخر اعمال می‌شود.</p>
              )}
              <ConditionEditor
                label="شرط اجرای اقدام"
                description="بدون شرط، اقدام در زمان انتخاب‌شده اجرا می‌شود."
                value={action.condition}
                onChange={(condition) => update(index, { condition })}
                fields={fields}
                lookupValues={lookups}
                workflow
              />
            </section>
          );
        }
      )}
      <Button
        type="button"
        variant="secondary"
        icon={Plus}
        disabled={!targets.length}
        onClick={() =>
          onChange({
            field_actions: [...actions, { id: browserId(), field: targets[0].code, phase: "enter", mode: "constant" }],
          })
        }
      >
        افزودن اقدام فیلدی
      </Button>
    </fieldset>
  );
}
