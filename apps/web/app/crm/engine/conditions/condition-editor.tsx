/**
 * Visual editor for "required if" / "visible if" rules. Each condition reads as a sentence
 * (input → comparison → value), groups combine conditions with "and"/"or", and a live summary
 * plus inline problems tell the user exactly what the rule does before it is saved.
 */
import { useCallback, useEffect, useId, useMemo, useState } from "react";
import { CircleAlert, FolderPlus, Plus, Trash2 } from "lucide-react";
import {
  CompactMultiSelector,
  PersianDatePicker,
  SearchableSelect,
  OptionField,
  zonedDateTime,
  zonedDateTimeToISO,
} from "@plane/ui";
import type { Condition, OptionsLoader, SchemaField, SchemaOption } from "@plane/ui";
import { api, useSlug } from "../../api/client";
import { WORK_STATUS_LABELS } from "../../work-statuses";
import { useMembers } from "../../api";
import { persianDate } from "../../utils";
import { enginePath } from "../api";
import type { FieldDefinition, LookupOptionDefinition } from "../api";
import {
  MAX_GROUP_DEPTH,
  MAX_GROUP_RULES,
  conditionProblems,
  describeCondition,
  dynamicOperand,
  leafProblem,
  newLeaf,
  operatorLabel,
  operatorsFor,
  parseNumber,
  simplifyCondition,
  valueInputFor,
  withField,
  withOperator,
} from "./condition-model";
import type { ChoiceOption, ConditionField, Group, Leaf } from "./condition-model";

const kindTitles: Partial<Record<FieldDefinition["kind"], string>> = {
  short_text: "متن کوتاه",
  long_text: "متن بلند",
  rich_text: "متن قالب‌دار",
  integer: "عدد صحیح",
  decimal: "عدد اعشاری",
  money: "مبلغ",
  percent: "درصد",
  rating: "امتیاز",
  computed: "محاسباتی",
  date: "تاریخ",
  datetime: "تاریخ و ساعت",
  date_range: "بازه تاریخ",
  checkbox: "بله/خیر",
  boolean: "بله/خیر",
  select: "انتخاب از فهرست",
  multi_select: "چندانتخابی",
  tags: "برچسب",
  user: "کاربر",
  unit: "واحد سازمانی",
  role: "نقش",
  file: "فایل",
  url: "نشانی وب",
  email: "ایمیل",
  phone: "تلفن",
  relation: "ارتباط با رکورد",
};
const CHOICE_KINDS = new Set(["select", "multi_select", "relation", "user", "unit", "role"]);
const STATUS_PROVIDERS = new Set(["work_states", "project_states"]);

const formatConditionDate = (value: string) => persianDate(value, { year: "numeric", month: "long", day: "numeric" });

/** Option lists for choice-like fields, loaded only for the kinds the form actually uses. */
function useChoiceOptions(fields: FieldDefinition[], lookupValues: LookupOptionDefinition[]) {
  const { data: members = [] } = useMembers(
    undefined,
    undefined,
    fields.some((field) => field.code === "__record_creator" && !field.choices)
  );
  return useMemo(
    () =>
      (field: ConditionField): ChoiceOption[] => {
        const definition = fields.find((item) => item.code === field.code);
        if (definition?.choices) return definition.choices;
        if (field.code === "__record_creator") return members.map((m) => ({ id: m.id, title: m.displayName }));
        if (STATUS_PROVIDERS.has(definition?.config.provider ?? ""))
          return Object.entries(WORK_STATUS_LABELS).map(([id, title]) => ({ id, title }));
        if (!field.lookup) return [];
        return lookupValues
          .filter((option) => option.category === field.lookup && option.is_active !== false)
          .map((option) => ({ id: field.config?.lookup_codes ? option.code : option.id, title: option.title }));
      },
    [fields, lookupValues, members]
  );
}

interface EditorContext {
  fields: FieldDefinition[];
  choicesFor: (field: ConditionField) => ChoiceOption[];
  rememberOptions: (fieldCode: string, values: SchemaOption[]) => void;
  workflow: boolean;
}

export function ConditionEditor({
  value,
  onChange,
  fields,
  lookupValues = [],
  label,
  description,
  workflow = false,
}: {
  value?: Condition | null;
  onChange: (value: Condition | null) => void;
  /** Inputs the rule may compare; pass only the ones available on this form. */
  fields: FieldDefinition[];
  lookupValues?: LookupOptionDefinition[];
  label: string;
  /** What happens while no condition is set, shown under the title. */
  description?: string;
  workflow?: boolean;
}) {
  const knownChoices = useChoiceOptions(fields, lookupValues);
  const [resolved, setResolved] = useState<Record<string, Record<string, SchemaOption>>>({});
  const rememberOptions = useCallback((fieldCode: string, values: SchemaOption[]) => {
    if (!values.length) return;
    setResolved((old) => {
      const current = old[fieldCode] ?? {};
      if (values.every((item) => current[item.id]?.title === item.title)) return old;
      return { ...old, [fieldCode]: { ...current, ...Object.fromEntries(values.map((item) => [item.id, item])) } };
    });
  }, []);
  const choicesFor = (field: ConditionField) => {
    const indexed = new Map(knownChoices(field).map((item) => [item.id, item]));
    for (const item of Object.values(resolved[field.code] ?? {})) indexed.set(item.id, item);
    return [...indexed.values()];
  };
  const context: EditorContext = { fields, choicesFor, rememberOptions, workflow };
  const root: Group | undefined = value ? ("rules" in value ? value : { op: "and", rules: [value] }) : undefined;
  const save = (next: Group | null) => onChange(simplifyCondition(next));
  const problems = conditionProblems(value, fields, workflow);
  const summary = describeCondition(value, fields, choicesFor, formatConditionDate);

  return (
    <section className="engine-condition" aria-label={label}>
      <header className="engine-condition-header">
        <div>
          <strong>{label}</strong>
          <p>
            {root
              ? "شرط‌های زیر بررسی می‌شوند؛ تا وقتی برقرار نباشند این قاعده اعمال نمی‌شود."
              : description || "شرطی تعیین نشده است؛ این قاعده هیچ‌وقت به‌صورت شرطی اعمال نمی‌شود."}
          </p>
        </div>
        {root && (
          <button type="button" className="engine-condition-link danger" onClick={() => onChange(null)}>
            حذف همه شرط‌ها
          </button>
        )}
      </header>
      {!root ? (
        fields.length ? (
          <button type="button" className="engine-condition-add primary" onClick={() => onChange(newLeaf(fields[0]))}>
            <Plus size={16} aria-hidden />
            افزودن شرط
          </button>
        ) : (
          <p className="engine-condition-note">
            ورودی دیگری برای مقایسه وجود ندارد؛ ابتدا ورودی‌های دیگر را به فرم اضافه کنید.
          </p>
        )
      ) : (
        <>
          <GroupEditor group={root} depth={0} context={context} onChange={save} />
          <div className="engine-condition-summary" role="status">
            <span>یعنی:</span> وقتی {summary || "…"}
          </div>
          {problems.length > 0 && (
            <div className="engine-condition-problems" role="alert">
              <CircleAlert size={16} aria-hidden />
              {problems.length === 1
                ? "یک شرط کامل نیست؛ تا کامل نشود ذخیره انجام نمی‌شود."
                : `${problems.length.toLocaleString("fa-IR")} شرط کامل نیستند؛ تا کامل نشوند ذخیره انجام نمی‌شود.`}
            </div>
          )}
        </>
      )}
    </section>
  );
}

function GroupEditor({
  group,
  depth,
  context,
  onChange,
}: {
  group: Group;
  depth: number;
  context: EditorContext;
  onChange: (group: Group | null) => void;
}) {
  const replace = (index: number, next: Condition | null) => {
    const rules = next
      ? group.rules.map((rule, i) => (i === index ? next : rule))
      : group.rules.filter((_, i) => i !== index);
    // A group without conditions is invalid on the server, so it disappears with its last condition.
    onChange(rules.length ? { ...group, rules } : null);
  };
  const full = group.rules.length >= MAX_GROUP_RULES;
  const joiner = group.op === "and" ? "و" : "یا";
  return (
    <div className={`engine-condition-group depth-${Math.min(depth, 3)}`}>
      {(group.rules.length > 1 || depth > 0) && (
        <div className="engine-condition-group-head">
          {depth > 0 && <span className="engine-condition-group-title">گروه شرط‌ها</span>}
          <div className="engine-condition-mode" role="radiogroup" aria-label="نحوه ترکیب شرط‌ها">
            {(
              [
                ["and", "همه برقرار باشند", "و"],
                ["or", "دست‌کم یکی برقرار باشد", "یا"],
              ] as const
            ).map(([op, title, short]) => (
              <button
                key={op}
                type="button"
                role="radio"
                aria-checked={group.op === op}
                className={group.op === op ? "active" : ""}
                onClick={() => onChange({ ...group, op })}
              >
                {title} <small>({short})</small>
              </button>
            ))}
          </div>
          {depth > 0 && (
            <button
              type="button"
              className="engine-condition-icon"
              aria-label="حذف گروه"
              title="حذف گروه"
              onClick={() => onChange(null)}
            >
              <Trash2 size={16} aria-hidden />
            </button>
          )}
        </div>
      )}
      <ol className="engine-condition-list">
        {group.rules.map((rule, index) => (
          // Conditions are positional and carry no id; the index is their identity.
          // eslint-disable-next-line react/no-array-index-key
          <li key={index}>
            {index > 0 && <span className="engine-condition-joiner">{joiner}</span>}
            {"rules" in rule ? (
              <GroupEditor group={rule} depth={depth + 1} context={context} onChange={(next) => replace(index, next)} />
            ) : (
              <RuleRow leaf={rule} number={index + 1} context={context} onChange={(next) => replace(index, next)} />
            )}
          </li>
        ))}
      </ol>
      <div className="engine-condition-actions">
        <button
          type="button"
          className="engine-condition-add"
          disabled={full}
          onClick={() => onChange({ ...group, rules: [...group.rules, newLeaf(context.fields[0])] })}
        >
          <Plus size={15} aria-hidden />
          شرط دیگر
        </button>
        {depth < MAX_GROUP_DEPTH && (
          <button
            type="button"
            className="engine-condition-add"
            disabled={full}
            title="چند شرط را با هم بسنجید؛ مثلاً «الف و (ب یا ج)»"
            onClick={() =>
              onChange({
                ...group,
                rules: [...group.rules, { op: group.op === "and" ? "or" : "and", rules: [newLeaf(context.fields[0])] }],
              })
            }
          >
            <FolderPlus size={15} aria-hidden />
            گروه شرط‌ها
          </button>
        )}
        {full && <small>حداکثر {MAX_GROUP_RULES.toLocaleString("fa-IR")} شرط در هر گروه</small>}
      </div>
    </div>
  );
}

function RuleRow({
  leaf,
  number,
  context,
  onChange,
}: {
  leaf: Leaf;
  number: number;
  context: EditorContext;
  onChange: (leaf: Leaf | null) => void;
}) {
  const { fields, choicesFor } = context;
  const field = fields.find((f) => f.code === leaf.field);
  const operators = operatorsFor(field, context.workflow);
  const choices = field ? choicesFor(field) : [];
  const input = valueInputFor(field, leaf.op, Boolean(field && CHOICE_KINDS.has(field.kind)));
  const live = dynamicOperand(leaf.value);
  const liveFields =
    context.workflow && field && !["between", "in", "not_in", "contains_any", "contains_all"].includes(leaf.op)
      ? fields.filter((item) => item.kind === field.kind && !item.config.secret && item.code !== field.code)
      : [];
  const sourceOptions = [
    { id: "", title: "مقدار ثابت" },
    ...(context.workflow && field?.kind === "user"
      ? [
          { id: "actor", title: "کاربر جاری" },
          { id: "assignee", title: "مسئول فعلی" },
        ]
      : []),
    ...liveFields.map((item) => ({ id: `field:${item.code}`, title: `فیلد ${item.title}` })),
  ];
  const problem = leafProblem(leaf, fields, context.workflow);
  const fieldOptions = [
    ...(field || !leaf.field ? [] : [{ id: leaf.field, title: `${leaf.field} (در دسترس نیست)` }]),
    ...fields.map((f) => ({ id: f.code, title: f.title, description: kindTitles[f.kind] })),
  ];
  return (
    <div className={`engine-condition-rule${problem ? " invalid" : ""}`}>
      <span className="engine-condition-number" aria-hidden>
        {number.toLocaleString("fa-IR")}
      </span>
      <div className="engine-condition-cells">
        <div className="engine-condition-cell">
          <SearchableSelect
            showLabel
            label="اگر ورودی"
            value={leaf.field}
            options={fieldOptions}
            onChange={(code) => {
              const next = fields.find((f) => f.code === code);
              if (next) onChange(withField(leaf, next, context.workflow));
            }}
          />
        </div>
        <div className="engine-condition-cell">
          <SearchableSelect
            showLabel
            label="به این شکل"
            value={operators.includes(leaf.op) ? leaf.op : ""}
            placeholder="نوع مقایسه…"
            options={operators.map((op) => ({ id: op, title: operatorLabel(op, field) }))}
            onChange={(op) => onChange(withOperator(leaf, op as Leaf["op"], field))}
          />
        </div>
        {input !== "none" && (
          <div className="engine-condition-cell value">
            {sourceOptions.length > 1 && (
              <SearchableSelect
                showLabel
                label="منبع مقدار شرط"
                options={sourceOptions}
                value={
                  live?.dynamic === "field"
                    ? `field:${live.field}`
                    : live?.dynamic === "today"
                      ? ""
                      : (live?.dynamic ?? "")
                }
                onChange={(source) =>
                  onChange({
                    ...leaf,
                    value: source.startsWith("field:")
                      ? { dynamic: "field", field: source.slice(6) }
                      : source === "actor" || source === "assignee"
                        ? { dynamic: source }
                        : "",
                  })
                }
              />
            )}
            {(!live || live.dynamic === "today") && (
              <ValueControl
                key={leaf.field}
                leaf={leaf}
                field={field}
                input={input}
                choices={choices}
                onChange={onChange}
                rememberOptions={context.rememberOptions}
              />
            )}
          </div>
        )}
      </div>
      <button
        type="button"
        className="engine-condition-icon"
        aria-label={`حذف شرط ${number.toLocaleString("fa-IR")}`}
        title="حذف شرط"
        onClick={() => onChange(null)}
      >
        <Trash2 size={16} aria-hidden />
      </button>
      {problem && (
        <p className="engine-condition-error">
          <CircleAlert size={14} aria-hidden />
          {problem}
        </p>
      )}
    </div>
  );
}

function ValueControl({
  leaf,
  field,
  input,
  choices,
  onChange,
  rememberOptions,
}: {
  leaf: Leaf;
  field?: FieldDefinition;
  input: ReturnType<typeof valueInputFor>;
  choices: ChoiceOption[];
  onChange: (leaf: Leaf) => void;
  rememberOptions: EditorContext["rememberOptions"];
}) {
  const raw = leaf.value;
  const set = (value: Leaf["value"]) => onChange({ ...leaf, value });
  if (leaf.op === "between") {
    const bounds = Array.isArray(raw) ? raw : ["", ""];
    return (
      <div className="engine-condition-date">
        <label>
          از عدد
          <input inputMode="decimal" value={bounds[0]} onChange={(event) => set([event.target.value, bounds[1]])} />
        </label>
        <label>
          تا عدد
          <input inputMode="decimal" value={bounds[1]} onChange={(event) => set([bounds[0], event.target.value])} />
        </label>
      </div>
    );
  }
  if (field?.kind === "tags" && (leaf.op === "contains_any" || leaf.op === "contains_all")) {
    return (
      <label>
        برچسب‌ها با ویرگول
        <input
          value={Array.isArray(raw) ? raw.join("،") : ""}
          onChange={(event) => set(event.target.value.split(/[،,]/).map((tag) => tag.trim()))}
        />
      </label>
    );
  }
  if (field && (input === "choice" || input === "choices") && field.code !== "__record_creator" && !field.choices) {
    return <ConditionOptionValue field={field} leaf={leaf} onChange={set} rememberOptions={rememberOptions} />;
  }
  if (input === "number") return <NumberValue value={raw} onChange={set} />;
  if (input === "date") {
    const today = Boolean(raw && typeof raw === "object" && !Array.isArray(raw) && "dynamic" in raw);
    const text = typeof raw === "string" ? raw : "";
    const dateOnly = field?.kind === "datetime" && text ? (zonedDateTime(text)?.date ?? "") : text;
    return (
      <div className="engine-condition-date">
        <SearchableSelect
          showLabel
          label="با"
          value={today ? "today" : "fixed"}
          options={[
            { id: "fixed", title: "یک تاریخ مشخص" },
            { id: "today", title: "تاریخ امروز (هر روز به‌روز)" },
          ]}
          onChange={(mode) => set(mode === "today" ? { dynamic: "today" } : "")}
        />
        {!today && (
          <PersianDatePicker
            label="تاریخ"
            value={dateOnly}
            onChange={(date) =>
              // Datetime fields hold instants, so the chosen day is compared from its local midnight.
              set(field?.kind === "datetime" && date ? (zonedDateTimeToISO(date, "00:00") ?? date) : date)
            }
          />
        )}
      </div>
    );
  }
  if (input === "choices")
    return (
      <CompactMultiSelector
        label="گزینه‌ها"
        options={choices}
        selected={Array.isArray(raw) ? raw : []}
        onChange={(ids) => set(ids)}
      />
    );
  if (input === "choice")
    return (
      <SearchableSelect
        showLabel
        label="مقدار"
        value={typeof raw === "string" ? raw : ""}
        placeholder={choices.length ? "انتخاب گزینه…" : "گزینه‌ای تعریف نشده"}
        options={choices}
        onChange={(id) => set(id)}
      />
    );
  return (
    <label className="engine-condition-text">
      <span>مقدار</span>
      <input
        value={typeof raw === "string" ? raw : ""}
        placeholder="متن مورد نظر را بنویسید"
        onChange={(event) => set(event.target.value)}
      />
    </label>
  );
}

/** Uses the field definition to fetch the same stored values that the condition evaluator compares. */
function ConditionOptionValue({
  field,
  leaf,
  onChange,
  rememberOptions,
}: {
  field: FieldDefinition;
  leaf: Leaf;
  onChange: (value: Leaf["value"]) => void;
  rememberOptions: EditorContext["rememberOptions"];
}) {
  const identifier = useId();
  const slug = useSlug() || "";
  const load: OptionsLoader = async (_field, search, page, _parent, selected, resolve) => {
    if (field.choices) {
      const results = field.choices.filter((choice) =>
        resolve ? selected?.includes(choice.id) : choice.title.includes(search)
      );
      rememberOptions(field.code, results);
      return { results, count: results.length };
    }
    const { data } = await api.get<{ results: SchemaOption[]; count: number }>(
      `${enginePath(encodeURIComponent(slug))}/condition-options/${encodeURIComponent(field.code)}/`,
      { params: { search, page, page_size: resolve ? 100 : 30, selected: selected?.join(","), resolve } }
    );
    rememberOptions(field.code, data.results);
    return data;
  };
  const schemaField: SchemaField = {
    id: field.code,
    code: field.code,
    title: "مقدار",
    kind: "select",
    is_active: true,
    binding: { field: field.code },
    config: { multiple: ["in", "not_in", "contains_any", "contains_all"].includes(leaf.op) },
  };
  return (
    <div>
      <label htmlFor={identifier}>مقدار</label>
      <OptionField
        key={`${slug}:${field.code}:${leaf.op}`}
        id={identifier}
        field={schemaField}
        value={leaf.value && typeof leaf.value === "object" && !Array.isArray(leaf.value) ? null : leaf.value}
        disabled={false}
        invalid={false}
        loadOptions={load}
        onChange={onChange}
      />
    </div>
  );
}

/** Keeps the typed text locally so partial numbers such as «۱۲.» or «-» stay editable. */
function NumberValue({ value, onChange }: { value: Leaf["value"]; onChange: (value: Leaf["value"]) => void }) {
  const external = typeof value === "number" ? String(value) : typeof value === "string" ? value : "";
  const [text, setText] = useState(external);
  useEffect(() => {
    setText((current) => (parseNumber(current) === parseNumber(external) && current !== "" ? current : external));
  }, [external]);
  return (
    <label className="engine-condition-text">
      <span>مقدار</span>
      <input
        inputMode="decimal"
        dir="ltr"
        value={text}
        placeholder="مثلاً ۱۰۰۰"
        onChange={(event) => {
          const next = event.target.value;
          setText(next);
          const parsed = parseNumber(next);
          onChange(next.trim() === "" ? "" : (parsed ?? next));
        }}
      />
    </label>
  );
}
