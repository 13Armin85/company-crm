import { ScrollableTable } from "@plane/ui";
/** Workflow designer of one record type: ordered steps and transitions, check, dry run and publish. */
import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { CompactMultiSelector, OptionField, SearchableSelect } from "@plane/ui";
import { CheckCircle2, FlaskConical, Plus, Send, Trash2 } from "lucide-react";
import {
  useCreateWorkflow,
  useNewWorkflowDraft,
  usePublishWorkflow,
  useSaveWorkflowDraft,
  useSimulateWorkflow,
  useUpdateWorkflow,
  useValidateWorkflow,
  useWorkflowDefinitions,
  useWorkflowMeta,
} from "../api/workflow";
import type {
  SimulatedStep,
  ValidationIssue,
  WorkflowDefinition,
  WorkflowGraph,
  WorkflowMeta,
  WorkflowStep,
  WorkflowTransition,
} from "../api/workflow";
import { Button, EmptyState, Skeleton } from "../components";
import { errorMessage, useWorkspaceAccess } from "../api";
import { useEngineDefinitions } from "../engine/api";
import type { FieldDefinition, LookupOptionDefinition } from "../engine/api";
import { ConditionEditor } from "../engine/rule-editors";
import { keyedRows, OrderHandle, reorder, WorkflowFieldActions } from "./field-actions";
import { api, useSlug } from "../api/client";
import { enginePath } from "../engine/api";
import type { EnginePage } from "../engine/api";
import {
  STEP_TYPE_LABELS,
  availableStepCode,
  changeStepType,
  deduplicateStepCodes,
  duplicateStepCodes,
  generalIssues,
  issuesForStep,
  issuesForTransition,
  isLeaveAssignmentPolicy,
  insertStepOnTransition,
  joinMinutes,
  localIssues,
  newStep,
  newTransition,
  orderedPath,
  removeStep,
  renameStep,
  splitMinutes,
  stepCodeProblem,
  versionLabel,
  workflowConditionFields,
} from "./model";

function IssueList({ issues }: { issues: ValidationIssue[] }) {
  if (!issues.length) return null;
  return (
    <ul className="workflow-errors" role="alert">
      {issues.map((issue) => (
        <li key={`${issue.step}|${issue.transition}|${issue.message}`}>{issue.message}</li>
      ))}
    </ul>
  );
}

/** Route map: steps in order with their outgoing transitions. Interactive when onSelect is given. */
export function PathPreview({
  graph,
  selected,
  issues = [],
  onSelect,
}: {
  graph: WorkflowGraph;
  selected?: string;
  issues?: ValidationIssue[];
  onSelect?: (code: string) => void;
}) {
  const steps = orderedPath(graph);
  return (
    <ol className={`workflow-path${onSelect ? " is-interactive" : ""}`} aria-label="نمای مسیر">
      {steps.map((step, index) => {
        const outgoing = graph.transitions
          .filter((row) => row.from === step.code)
          .map((row) => `${row.label || row.code} ← ${graph.steps.find((s) => s.code === row.to)?.title || row.to}`)
          .join(" · ");
        const problems = issuesForStep(issues, step.code).length;
        const body = (
          <>
            <span className="workflow-path-index" aria-hidden="true">
              {(index + 1).toLocaleString("fa-IR")}
            </span>
            <span className="workflow-path-text">
              <strong>{step.title || step.code}</strong>
              <small>{STEP_TYPE_LABELS[step.type]}</small>
              <span>{outgoing}</span>
            </span>
            {problems > 0 && (
              <b className="workflow-path-issues" aria-label={`${problems.toLocaleString("fa-IR")} مشکل`}>
                {problems.toLocaleString("fa-IR")}
              </b>
            )}
          </>
        );
        return (
          <li
            key={`step-${graph.steps.indexOf(step)}`}
            className={`workflow-path-${step.type}${selected === step.code ? " is-selected" : ""}`}
          >
            {onSelect ? (
              <button type="button" aria-pressed={selected === step.code} onClick={() => onSelect(step.code)}>
                {body}
              </button>
            ) : (
              body
            )}
          </li>
        );
      })}
    </ol>
  );
}

export function SimulationResult({ path }: { path: SimulatedStep[] }) {
  return (
    <ScrollableTable className="workflow-simulation" aria-label="نتیجهٔ آزمایش">
      <thead>
        <tr>
          <th>مرحله</th>
          <th>مسئول</th>
          <th>مهلت</th>
          <th>انتقال</th>
        </tr>
      </thead>
      <tbody>
        {path.map((row) => (
          <tr key={`${row.step}-${row.entered_at}`}>
            <td>{row.title}</td>
            <td>
              {row.error ? (
                <span className="workflow-error-text">{row.error}</span>
              ) : (
                row.assignee?.name || (row.candidates.length ? row.candidates.map((p) => p.name).join("، ") : "—")
              )}
              {row.assignment_reason && <small> ({row.assignment_reason})</small>}
            </td>
            <td>{row.target_text || "—"}</td>
            <td>
              {row.transition ? `${row.transition.label}${row.transition.auto ? " (خودکار)" : ""}` : "—"}
              {keyedRows(row.conditions, (check) => check.title).map(({ row: check, key }) => (
                <p key={key}>
                  {check.title} · {check.matches ? "شرط برقرار" : "شرط برقرار نیست"}
                </p>
              ))}
              {keyedRows(row.field_changes, (change) => `${change.phase}:${change.field}`).map(
                ({ row: change, key }) => (
                  <p key={key}>
                    {change.phase === "enter" ? "ورود" : "خروج"} · {change.field} · {String(change.before ?? "خالی")} ←{" "}
                    {String(change.after ?? "خالی")}
                  </p>
                )
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </ScrollableTable>
  );
}

/** Plain-language description of who handles a step. */
function assigneeText(step: WorkflowStep, meta: WorkflowMeta) {
  const rule = step.assignee;
  if (rule.type === "user")
    return meta.members.find((row) => row.id === rule.user_id)?.name || "یک کاربر (انتخاب نشده)";
  if (rule.type === "role") return `نقش ${meta.roles.find((row) => row.id === rule.role_id)?.name || "(انتخاب نشده)"}`;
  if (rule.type === "record_field")
    return (meta.fields || []).find((row) => row.code === rule.field)?.title || "کاربرِ ثبت‌شده در فرم";
  return meta.assignee_types[rule.type] || "—";
}

/** "۲ ساعت و ۳۰ دقیقه" or "بدون مهلت". */
function durationText(total?: number | null) {
  const { hours, minutes } = splitMinutes(total);
  if (!hours && !minutes) return "بدون مهلت";
  const parts = [
    hours ? `${hours.toLocaleString("fa-IR")} ساعت` : "",
    minutes ? `${minutes.toLocaleString("fa-IR")} دقیقه` : "",
  ];
  return `${parts.filter(Boolean).join(" و ")} کاری`;
}

function Advanced({ summary, children }: { summary: string; children: ReactNode }) {
  return (
    <details className="workflow-more">
      <summary>{summary}</summary>
      <div className="workflow-more-body">{children}</div>
    </details>
  );
}

export function StepCodeInput({
  code,
  otherCodes = [],
  onRename,
}: {
  code: string;
  otherCodes?: string[];
  onRename: (code: string) => void;
}) {
  const [value, setValue] = useState(code);
  const messageId = useId();
  useEffect(() => setValue(code), [code]);
  const problem = stepCodeProblem(value);
  const resolvedCode = availableStepCode(value, otherCodes);
  return (
    <label className="workflow-field">
      <span>کد مرحله (انگلیسی)</span>
      <input
        value={value}
        dir="ltr"
        aria-invalid={Boolean(problem)}
        aria-describedby={problem ? messageId : undefined}
        onChange={(event) => setValue(event.target.value)}
        onBlur={() => {
          if (!problem) {
            setValue(resolvedCode);
            if (resolvedCode !== code) onRename(resolvedCode);
          }
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.preventDefault();
            event.currentTarget.blur();
          }
          if (event.key === "Escape") {
            event.preventDefault();
            setValue(code);
          }
        }}
      />
      {problem && (
        <small id={messageId} role="alert" className="workflow-error-text">
          {problem}
        </small>
      )}
      {!problem && value !== resolvedCode && (
        <small role="status">این کد استفاده شده است؛ کد یکتای «{resolvedCode}» برای این مرحله ثبت می‌شود.</small>
      )}
    </label>
  );
}

export function StepInsertionForm({
  graph,
  step,
  onInsert,
  onCancel,
}: {
  graph: WorkflowGraph;
  step: WorkflowStep;
  onInsert: (index: number) => void;
  onCancel: () => void;
}) {
  const [selected, setSelected] = useState("");
  const choices = graph.transitions.flatMap((edge, index) => {
    const source = graph.steps.find((row) => row.code === edge.from && row.type !== "end");
    const target = graph.steps.find((row) => row.code === edge.to);
    return source && target && edge.from !== edge.to && ["advance", "approve", "end"].includes(edge.kind)
      ? [
          {
            id: String(index),
            title: `${source.title} (${source.code}) ← ${edge.label || edge.code} [${edge.code}] ← ${target.title} (${target.code})`,
          },
        ]
      : [];
  });
  const valid = choices.some((choice) => choice.id === selected) && !duplicateStepCodes(graph).length;
  return (
    <form
      className="workflow-settings"
      aria-label="جای مرحلهٔ جدید"
      onSubmit={(event) => {
        event.preventDefault();
        if (valid) onInsert(Number(selected));
      }}
    >
      <strong>جای «{step.title}» در مسیر</strong>
      <p className="workflow-muted">
        مرحله داخل مسیر انتخابی قرار می‌گیرد؛ شرط مسیر قبلی حفظ می‌شود و مرحلهٔ جدید دکمهٔ ادامه خواهد داشت.
      </p>
      <SearchableSelect
        showLabel
        label="مرحله بین کدام دو مرحله قرار بگیرد؟"
        value={selected}
        onChange={setSelected}
        options={choices}
      />
      {!choices.length && (
        <p role="status">ابتدا یک مسیر بین مراحل موجود تعریف کنید؛ سپس مرحله را داخل آن قرار دهید.</p>
      )}
      <div className="workflow-toolbar">
        <Button type="submit" disabled={!valid}>
          درج مرحله در مسیر
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          انصراف
        </Button>
      </div>
    </form>
  );
}

export function TransitionCreationForm({
  graph,
  step,
  meta,
  onCreate,
  onCancel,
}: {
  graph: WorkflowGraph;
  step: WorkflowStep;
  meta: WorkflowMeta;
  onCreate: (row: WorkflowTransition) => void;
  onCancel: () => void;
}) {
  const [target, setTarget] = useState("");
  const [kind, setKind] = useState<WorkflowTransition["kind"]>(step.type === "approval" ? "approve" : "advance");
  const options = graph.steps
    .filter((row) => row.code !== step.code)
    .map((row) => ({ id: row.code, title: `${row.title} (${row.code})` }));
  const valid = options.some((row) => row.id === target) && !duplicateStepCodes(graph).length;
  return (
    <form
      className="workflow-settings"
      aria-label="مسیر خروجی جدید"
      onSubmit={(event) => {
        event.preventDefault();
        if (valid) onCreate({ ...newTransition(graph, step.code, target), kind, label: meta.transition_kinds[kind] });
      }}
    >
      <SearchableSelect
        showLabel
        label="بعد از این مرحله به کجا برود؟"
        value={target}
        onChange={setTarget}
        options={options}
      />
      <SearchableSelect
        showLabel
        label="عمل این مسیر چیست؟"
        value={kind}
        onChange={(value) => setKind(value as WorkflowTransition["kind"])}
        options={Object.entries(meta.transition_kinds)
          .filter(([id]) => !isLeaveAssignmentPolicy(meta.assignee_policy) || id !== "refer")
          .map(([id, title]) => ({ id, title }))}
      />
      <div className="workflow-toolbar">
        <Button type="submit" disabled={!valid}>
          ثبت مسیر خروجی
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          انصراف
        </Button>
      </div>
    </form>
  );
}

export function StepEditor({
  step,
  meta,
  issues,
  readOnly,
  onChange,
  onRename,
  onRemove,
  otherStepCodes = [],
}: {
  step: WorkflowStep;
  meta: WorkflowMeta;
  issues: ValidationIssue[];
  readOnly: boolean;
  onChange: (next: WorkflowStep) => void;
  onRename: (code: string) => void;
  onRemove: () => void;
  otherStepCodes?: string[];
}) {
  const fields = (meta.fields || []).map((field) => ({ id: field.code, title: field.title }));
  const duration = splitMinutes(step.target_minutes);
  const set = (patch: Partial<WorkflowStep>) => onChange({ ...step, ...patch });
  const leaveAssignment = isLeaveAssignmentPolicy(meta.assignee_policy);
  return (
    <fieldset className="workflow-step-editor" disabled={readOnly} aria-label={`مرحلهٔ ${step.title}`}>
      <legend className="sr-only">ویرایش مرحلهٔ {step.title || step.code}</legend>
      <IssueList issues={issues} />
      <div className="workflow-row">
        <label className="workflow-field">
          <span>نام مرحله</span>
          <input value={step.title} onChange={(event) => set({ title: event.target.value })} />
        </label>
        <SearchableSelect
          showLabel
          label="نوع مرحله"
          value={step.type}
          onChange={(type) => onChange(changeStepType(step, type as WorkflowStep["type"], meta.assignee_policy))}
          options={Object.entries(meta.step_types).map(([id, title]) => ({ id, title }))}
        />
      </div>
      {leaveAssignment && step.type === "start" && (
        <p className="workflow-muted">ثبت و امضای شروع را خود متقاضی انجام می‌دهد؛ انتخاب مسئول جداگانه لازم نیست.</p>
      )}
      {step.type === "end" && <p className="workflow-muted">مرحلهٔ پایان بدون مسئول و مهلت است.</p>}
      {step.type !== "end" && !(leaveAssignment && step.type === "start") && (
        <>
          <div className="workflow-row">
            <SearchableSelect
              showLabel
              label="چه کسی این مرحله را انجام می‌دهد؟"
              value={step.assignee.type}
              onChange={(type) => set({ assignee: { type: type as WorkflowStep["assignee"]["type"] } })}
              options={Object.entries(meta.assignee_types)
                .filter(([id]) => !leaveAssignment || id === "role" || id === "user")
                .map(([id, title]) => ({ id, title }))}
            />
            {step.assignee.type === "user" && (
              <SearchableSelect
                showLabel
                label="کدام کاربر؟"
                value={step.assignee.user_id || ""}
                onChange={(user_id) => set({ assignee: { ...step.assignee, user_id } })}
                options={meta.members.map((row) => ({ id: row.id, title: row.name }))}
              />
            )}
            {step.assignee.type === "role" && (
              <SearchableSelect
                showLabel
                label="کدام نقش؟"
                value={step.assignee.role_id || ""}
                onChange={(role_id) => set({ assignee: { ...step.assignee, role_id } })}
                options={meta.roles.map((row) => ({ id: row.id, title: row.name }))}
              />
            )}
            {!leaveAssignment && step.assignee.type === "record_field" && (
              <SearchableSelect
                showLabel
                label="کدام فیلد فرم؟"
                value={step.assignee.field || ""}
                onChange={(field) => set({ assignee: { ...step.assignee, field } })}
                options={(meta.fields || [])
                  .filter((field) => field.kind === "user")
                  .map((field) => ({ id: field.code, title: field.title }))}
              />
            )}
          </div>
          <div className="workflow-duration" role="group" aria-label="مهلت انجام">
            <span>چقدر وقت دارد؟</span>
            <label className="workflow-field">
              <input
                type="number"
                min={0}
                aria-label="ساعت کاری"
                value={duration.hours}
                onChange={(event) => set({ target_minutes: joinMinutes(Number(event.target.value), duration.minutes) })}
              />
              <small>ساعت کاری</small>
            </label>
            <label className="workflow-field">
              <input
                type="number"
                min={0}
                max={59}
                aria-label="دقیقه"
                value={duration.minutes}
                onChange={(event) => set({ target_minutes: joinMinutes(duration.hours, Number(event.target.value)) })}
              />
              <small>دقیقه</small>
            </label>
            <small className="workflow-muted">صفر یعنی بدون مهلت.</small>
          </div>
        </>
      )}
      <label className="workflow-field">
        <span>راهنما برای انجام‌دهنده (اختیاری)</span>
        <input
          value={step.help || ""}
          placeholder="مثلاً: مدارک را بررسی و نتیجه را ثبت کنید"
          onChange={(event) => set({ help: event.target.value })}
        />
      </label>
      <Advanced summary="تنظیمات بیشتر این مرحله">
        <div className="workflow-row">
          <StepCodeInput code={step.code} otherCodes={otherStepCodes} onRename={onRename} />
          <SearchableSelect
            showLabel
            label="وضعیت رکورد در این مرحله"
            value={step.status_code}
            onChange={(status_code) => set({ status_code })}
            options={(meta.statuses || []).map((row) => ({ id: row.code, title: row.title }))}
          />
          {step.type !== "end" && (
            <SearchableSelect
              showLabel
              label="اگر انجام‌دهنده غایب بود"
              value={step.absence_policy || "delegate"}
              onChange={(absence_policy) => set({ absence_policy: absence_policy as "delegate" | "keep" })}
              options={[
                { id: "delegate", title: "جانشین فعال جایگزین شود" },
                { id: "keep", title: "همان مسئول بماند" },
              ]}
            />
          )}
        </div>
        {step.type !== "end" && (
          <>
            <div className="workflow-row">
              <SearchableSelect
                showLabel
                label="یادآوری نزدیک موعد"
                value={step.reminder?.type || ""}
                onChange={(type) =>
                  set({
                    reminder: type ? { type: type as "percent" | "minutes", value: step.reminder?.value || 80 } : null,
                  })
                }
                options={[
                  { id: "", title: "بدون یادآوری" },
                  { id: "percent", title: "پس از گذشت درصدی از مدت" },
                  { id: "minutes", title: "چند دقیقهٔ کاری مانده به موعد" },
                ]}
              />
              {step.reminder && (
                <label className="workflow-field">
                  <span>{step.reminder.type === "percent" ? "درصد" : "دقیقه"}</span>
                  <input
                    type="number"
                    min={1}
                    value={step.reminder.value}
                    onChange={(event) => set({ reminder: { ...step.reminder!, value: Number(event.target.value) } })}
                  />
                </label>
              )}
            </div>
            <div className="workflow-checks">
              {Object.entries(meta.pause_kinds).map(([kind, title]) => (
                <label key={kind} className="workflow-check">
                  <input
                    type="checkbox"
                    checked={Boolean(step.pause?.[kind as "customer" | "formal"])}
                    onChange={(event) => set({ pause: { ...step.pause, [kind]: event.target.checked } })}
                  />
                  اجازهٔ «{title}» (زمان متوقف می‌شود)
                </label>
              ))}
            </div>
            <CompactMultiSelector
              label="فیلدهایی که باید پیش از ادامه پر شوند"
              options={fields}
              selected={step.required_fields || []}
              onChange={(required_fields) => set({ required_fields })}
            />
            <label className="workflow-check">
              <input
                type="checkbox"
                checked={Boolean(step.lock_fields)}
                onChange={(event) => set({ lock_fields: event.target.checked })}
              />
              در این مرحله فقط فیلدهای انتخاب‌شده قابل ویرایش باشند
            </label>
            {step.lock_fields && (
              <CompactMultiSelector
                label="فیلدهای قابل ویرایش"
                options={fields}
                selected={step.editable_fields || []}
                onChange={(editable_fields) => set({ editable_fields })}
              />
            )}
          </>
        )}
      </Advanced>
      {!readOnly && (
        <div className="workflow-editor-foot">
          <Button variant="ghost" icon={Trash2} onClick={onRemove}>
            حذف این مرحله
          </Button>
        </div>
      )}
    </fieldset>
  );
}

export function TransitionEditor({
  row,
  graph,
  meta,
  fields,
  lookupValues,
  issues,
  readOnly,
  onChange,
  onRemove,
  ticketRules = false,
}: {
  row: WorkflowTransition;
  graph: WorkflowGraph;
  meta: WorkflowMeta;
  fields: FieldDefinition[];
  lookupValues: LookupOptionDefinition[];
  issues: ValidationIssue[];
  readOnly: boolean;
  onChange: (next: WorkflowTransition) => void;
  onRemove: () => void;
  ticketRules?: boolean;
}) {
  const steps = graph.steps.map((step) => ({ id: step.code, title: `${step.title || step.code} (${step.code})` }));
  const set = (patch: Partial<WorkflowTransition>) => onChange({ ...row, ...patch });
  const reasonForced = row.kind === "reject" || row.kind === "return";
  return (
    <fieldset
      className={`workflow-transition-editor is-${row.kind}`}
      disabled={readOnly}
      aria-label={`دکمهٔ ${row.label}`}
    >
      <legend className="sr-only">دکمهٔ {row.label || row.code}</legend>
      <IssueList issues={issues} />
      <div className="workflow-button-line">
        <label className="workflow-field">
          <span>متن دکمه</span>
          <input value={row.label} placeholder="مثلاً: تأیید" onChange={(event) => set({ label: event.target.value })} />
        </label>
        <span className="workflow-button-arrow" aria-hidden="true">
          ←
        </span>
        <SearchableSelect
          showLabel
          label="کار به کدام مرحله برود؟"
          value={row.to}
          onChange={(to) => set({ to })}
          options={steps}
        />
        <SearchableSelect
          showLabel
          label="معنی این دکمه"
          value={row.kind}
          onChange={(kind) => set({ kind: kind as WorkflowTransition["kind"] })}
          options={Object.entries(meta.transition_kinds)
            .filter(([id]) => !isLeaveAssignmentPolicy(meta.assignee_policy) || id !== "refer")
            .map(([id, title]) => ({ id, title }))}
        />
        {!readOnly && (
          <button
            type="button"
            className="workflow-icon-remove"
            aria-label={`حذف دکمهٔ ${row.label}`}
            title="حذف دکمه"
            onClick={onRemove}
          >
            <Trash2 size={16} aria-hidden="true" />
          </button>
        )}
      </div>
      <Advanced summary="شرط و تنظیمات بیشتر این دکمه">
        <div className="workflow-row">
          <SearchableSelect
            showLabel
            label="از مرحلهٔ"
            value={row.from}
            onChange={(from) => set({ from })}
            options={steps}
          />
        </div>
        <div className="workflow-checks">
          <label className="workflow-check">
            <input
              type="checkbox"
              checked={reasonForced || Boolean(row.reason_required)}
              disabled={reasonForced}
              onChange={(event) => set({ reason_required: event.target.checked })}
            />
            نوشتن دلیل الزامی است
          </label>
          <label className="workflow-check">
            <input
              type="checkbox"
              checked={Boolean(row.auto)}
              disabled={reasonForced}
              onChange={(event) => set({ auto: event.target.checked })}
            />
            خودکار انجام شود (وقتی شرط برقرار است)
          </label>
        </div>
        {ticketRules && (
          <label className="workflow-check">
            <input
              type="checkbox"
              checked={Boolean(row.default)}
              onChange={(event) =>
                set({ default: event.target.checked, condition: event.target.checked ? null : row.condition })
              }
            />
            خروجی پیش‌فرض وقتی هیچ شرطی برقرار نیست
          </label>
        )}
        {!row.default && (
          <ConditionEditor
            label="فقط وقتی نمایش داده شود که…"
            description="بدون شرط، این دکمه همیشه در دسترس است."
            value={row.condition ?? null}
            fields={fields}
            lookupValues={lookupValues}
            onChange={(condition) => set({ condition })}
            workflow={ticketRules}
          />
        )}
      </Advanced>
    </fieldset>
  );
}

function CreateWorkflowForm({
  entity,
  fixedSubtype,
  meta,
  onCreated,
}: {
  entity: string;
  fixedSubtype?: string;
  meta: WorkflowMeta;
  onCreated: (id: string) => void;
}) {
  const create = useCreateWorkflow();
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("standard");
  const [subtype, setSubtype] = useState(fixedSubtype || "");
  const [project, setProject] = useState("");
  const [statusField, setStatusField] = useState(meta.status_field || "");
  const subtypes = meta.entities.find((row) => row.code === entity)?.subtypes || [];
  const [managerClose, setManagerClose] = useState(false);
  return (
    <form
      className="workflow-form"
      aria-label="گردش‌کار جدید"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!title.trim()) return;
        const created = await create.mutateAsync({
          entity,
          title: title.trim(),
          kind,
          ...(fixedSubtype || subtype ? { subtype: fixedSubtype || subtype } : {}),
          ...(project && entity === "ticket" ? { project } : {}),
          settings:
            kind === "fast_path"
              ? { require_manager_close: managerClose }
              : meta.status_fields?.length
                ? { status_field: statusField }
                : {},
        });
        onCreated(created.id);
        setTitle("");
      }}
    >
      <div className="workflow-row">
        <label className="workflow-field">
          <span>نام گردش‌کار</span>
          <input
            value={title}
            placeholder="مثلاً: تأیید درخواست خرید"
            onChange={(event) => setTitle(event.target.value)}
            required
          />
        </label>
        <SearchableSelect
          showLabel
          label="نوع"
          value={kind}
          onChange={setKind}
          options={[
            { id: "standard", title: "مسیر عادی" },
            ...(entity === "ticket" ? [{ id: "fast_path", title: "مسیر کوتاه (ثبت ← رسیدگی ← حل)" }] : []),
          ]}
        />
        {!fixedSubtype && subtypes.length > 0 && (
          <SearchableSelect
            showLabel
            label="برای کدام نوع کار؟"
            value={subtype}
            onChange={setSubtype}
            options={[{ id: "", title: "همهٔ انواع" }, ...subtypes.map((row) => ({ id: row.code, title: row.title }))]}
          />
        )}
        {entity === "ticket" && (
          <SearchableSelect
            showLabel
            label="پروژهٔ این مسیر"
            value={project}
            onChange={setProject}
            options={[
              { id: "", title: "همهٔ پروژه‌ها (مسیر پیش‌فرض)" },
              ...(meta.projects ?? []).map((row) => ({ id: row.id, title: row.name })),
            ]}
          />
        )}
      </div>
      {Boolean(meta.status_fields?.length) && (
        <SearchableSelect
          showLabel
          label="وضعیت این رکورد در کدام ورودی ثبت می‌شود؟"
          value={statusField}
          onChange={setStatusField}
          options={[
            { id: "", title: "بدون ورودی وضعیت (فقط مرحلهٔ گردش‌کار)" },
            ...(meta.status_fields || []).map((field) => ({ id: field.code, title: field.title })),
          ]}
        />
      )}
      {kind === "fast_path" && (
        <label className="workflow-check">
          <input type="checkbox" checked={managerClose} onChange={(event) => setManagerClose(event.target.checked)} />
          بستن تیکت با تأیید مدیر مستقیم
        </label>
      )}
      <Button type="submit" icon={Plus} disabled={create.isPending}>
        ساخت گردش‌کار
      </Button>
    </form>
  );
}

/** Definition-level settings: on/off, overall deadline and whose record this is. */
export function DefinitionSettings({
  definition,
  meta,
  readOnly,
  pending,
  onSave,
}: {
  definition: WorkflowDefinition;
  meta: WorkflowMeta;
  readOnly: boolean;
  pending?: boolean;
  onSave: (body: { is_active: boolean; settings: Record<string, unknown> }) => void;
}) {
  const [active, setActive] = useState(definition.is_active);
  const [total, setTotal] = useState(splitMinutes(definition.settings.instance_target_minutes));
  const [subjectField, setSubjectField] = useState(definition.settings.subject_field || "");
  const [statusField, setStatusField] = useState(definition.settings.status_field || "");
  const [managerClose, setManagerClose] = useState(Boolean(definition.settings.require_manager_close));
  const [withdrawSteps, setWithdrawSteps] = useState<string[]>(definition.settings.withdraw_steps || []);
  const [cancelStatus, setCancelStatus] = useState(definition.settings.cancel_status || "cancelled");
  const isCorrespondence = Boolean(
    meta.entities?.find((row) => row.code === definition.entity)?.internal_correspondence
  );
  const designedSteps =
    (definition.versions.find((version) => version.status === "published") || definition.versions[0])?.graph.steps ||
    [];
  const userFields = isLeaveAssignmentPolicy(meta.assignee_policy)
    ? []
    : (meta.fields || []).filter((field) => field.kind === "user");
  const minutes = joinMinutes(total.hours, total.minutes);
  return (
    <form
      className="workflow-settings"
      aria-label="تنظیمات گردش‌کار"
      onSubmit={(event) => {
        event.preventDefault();
        onSave({
          is_active: active,
          settings: {
            instance_target_minutes: minutes || null,
            subject_field: subjectField || null,
            ...(meta.status_fields?.length ? { status_field: statusField || null } : {}),
            ...(definition.kind === "fast_path" ? { require_manager_close: managerClose } : {}),
            ...(isCorrespondence ? { withdraw_steps: withdrawSteps, cancel_status: cancelStatus } : {}),
          },
        });
      }}
    >
      <fieldset disabled={readOnly}>
        <label className="workflow-check">
          <input type="checkbox" checked={active} onChange={(event) => setActive(event.target.checked)} />
          فعال: رکوردهای جدید این بخش خودکار با این گردش‌کار شروع شوند
        </label>
        <div className="workflow-duration" role="group" aria-label="مهلت کل">
          <span>مهلت کل کار (از ثبت تا پایان)</span>
          <label className="workflow-field">
            <input
              type="number"
              min={0}
              aria-label="ساعت کاری کل"
              value={total.hours}
              onChange={(event) => setTotal({ ...total, hours: Number(event.target.value) })}
            />
            <small>ساعت کاری</small>
          </label>
          <label className="workflow-field">
            <input
              type="number"
              min={0}
              max={59}
              aria-label="دقیقهٔ کل"
              value={total.minutes}
              onChange={(event) => setTotal({ ...total, minutes: Number(event.target.value) })}
            />
            <small>دقیقه</small>
          </label>
          <small className="workflow-muted">صفر یعنی بدون مهلت کل.</small>
        </div>
        {userFields.length > 0 && (
          <SearchableSelect
            showLabel
            label="«فرد رکورد» کیست؟ (برای مدیر مستقیم و مسئول)"
            value={subjectField}
            onChange={setSubjectField}
            options={[
              { id: "", title: "ثبت‌کنندهٔ رکورد" },
              ...userFields.map((field) => ({ id: field.code, title: `فیلد «${field.title}»` })),
            ]}
          />
        )}
        {Boolean(meta.status_fields?.length) && (
          <SearchableSelect
            showLabel
            label="ورودی وضعیت رکورد"
            value={statusField}
            onChange={setStatusField}
            options={[
              { id: "", title: "بدون ورودی وضعیت (فقط مرحلهٔ گردش‌کار)" },
              ...(meta.status_fields || []).map((field) => ({ id: field.code, title: field.title })),
            ]}
          />
        )}
        {definition.kind === "fast_path" && (
          <label className="workflow-check">
            <input type="checkbox" checked={managerClose} onChange={(event) => setManagerClose(event.target.checked)} />
            بستن تیکت با تأیید مدیر مستقیم
          </label>
        )}
        {isCorrespondence && (
          <div className="workflow-settings-withdraw">
            <h3>پس‌گرفتن درخواست مکاتبه</h3>
            <p className="workflow-muted">
              درخواست‌دهنده تا پیش از نخستین تأیید، فقط در مرحله‌های انتخاب‌شده می‌تواند درخواست را پس بگیرد.
            </p>
            <SearchableSelect
              showLabel
              label="وضعیت درخواست پس از پس‌گرفتن"
              value={cancelStatus}
              onChange={setCancelStatus}
              options={(meta.statuses || []).map((row) => ({ id: row.code, title: row.title }))}
            />
            {designedSteps
              .filter((step) => step.type !== "end")
              .map((step) => (
                <label className="workflow-check" key={step.code}>
                  <input
                    type="checkbox"
                    checked={withdrawSteps.includes(step.code)}
                    onChange={(event) =>
                      setWithdrawSteps(
                        event.target.checked
                          ? [...withdrawSteps, step.code]
                          : withdrawSteps.filter((code) => code !== step.code)
                      )
                    }
                  />
                  {step.title}
                </label>
              ))}
          </div>
        )}
        {!readOnly && (
          <Button type="submit" variant="secondary" disabled={pending}>
            ذخیرهٔ تنظیمات
          </Button>
        )}
      </fieldset>
    </form>
  );
}

function DefinitionEditor({
  definition,
  meta: baseMeta,
  canDesign,
  canPublish,
}: {
  definition: WorkflowDefinition;
  meta: WorkflowMeta;
  canDesign: boolean;
  canPublish: boolean;
}) {
  const scopedMeta = useWorkflowMeta(
    definition.entity,
    definition.subtype || undefined,
    definition.settings.status_field ?? ""
  );
  const meta = scopedMeta.data || baseMeta;
  const versions = definition.versions;
  const draft = versions.find((row) => row.status === "draft");
  const published = versions.find((row) => row.status === "published");
  const [versionId, setVersionId] = useState((draft || published || versions[0]).id);
  const version = versions.find((row) => row.id === versionId) || versions[0];
  const [graph, setGraph] = useState<WorkflowGraph>(version.graph);
  const latestGraph = useRef(graph);
  useEffect(() => {
    latestGraph.current = graph;
  }, [graph]);
  const [issues, setIssues] = useState<ValidationIssue[] | null>(null);
  const [checkedGraph, setCheckedGraph] = useState<WorkflowGraph | null>(null);
  const [runError, setRunError] = useState("");
  const [path, setPath] = useState<SimulatedStep[] | null>(null);
  const [pendingStep, setPendingStep] = useState<WorkflowStep | null>(null);
  const [pendingTransitionIndex, setPendingTransitionIndex] = useState<number | null>(null);
  const [sampleSubject, setSampleSubject] = useState("");
  const [sampleTicket, setSampleTicket] = useState("");
  const [sampleStep, setSampleStep] = useState("");
  const slug = useSlug() ?? "";
  const internal = meta.entities?.some((row) => row.code === definition.entity && row.internal_correspondence);
  const ticketRules = ["ticket", "task"].includes(definition.entity) || Boolean(internal);
  const [openIndex, setOpenIndex] = useState<number | null>(null);
  const save = useSaveWorkflowDraft();
  const validate = useValidateWorkflow();
  const simulate = useSimulateWorkflow();
  const publish = usePublishWorkflow();
  const newDraft = useNewWorkflowDraft();
  const update = useUpdateWorkflow();
  const { data: allFields = [] } = useEngineDefinitions<FieldDefinition>("fields");
  const { data: lookupValues = [] } = useEngineDefinitions<LookupOptionDefinition>("values");
  useEffect(() => {
    setGraph(version.graph);
    setIssues(null);
    setCheckedGraph(null);
    setRunError("");
    setPendingStep(null);
    setPendingTransitionIndex(null);
    setPath(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- Only switching version identity should reset the local graph; a refetch of this version must preserve edits.
  }, [version.id]);
  const readOnly = !version.is_editable || !canDesign;
  const conditionFields = useMemo(
    () => workflowConditionFields(meta.fields, allFields, meta.members, meta.roles),
    [allFields, meta.fields, meta.members, meta.roles]
  );
  const reportCurrent = checkedGraph === graph;
  const shown = reportCurrent && issues ? issues : localIssues(graph);
  const duplicateCodes = duplicateStepCodes(graph);
  const ordered = orderedPath(graph);
  const stepCodes = new Set(graph.steps.map((row) => row.code));
  const orphans = graph.transitions.map((row, index) => ({ row, index })).filter(({ row }) => !stepCodes.has(row.from));
  const statusLabel = { draft: "پیش‌نویس", published: "منتشرشده", retired: "بازنشسته" }[version.status];
  const titleOf = (code: string) => graph.steps.find((row) => row.code === code)?.title || code;
  const run = async (kind: "validate" | "simulate" | "publish") => {
    setRunError("");
    try {
      if (kind === "simulate") {
        const result = await simulate.mutateAsync({
          id: version.id,
          graph,
          values: {},
          subject: sampleSubject || undefined,
          ticket: sampleTicket || undefined,
          from_step: sampleStep || undefined,
        });
        setIssues(result.issues);
        setPath(result.path);
        setCheckedGraph(graph);
        return;
      }
      const report = await validate.mutateAsync({ id: version.id, graph });
      setIssues(report.issues);
      setCheckedGraph(graph);
      if (kind === "publish" && report.valid) {
        if (latestGraph.current !== graph) {
          setRunError("مسیر هنگام بررسی تغییر کرد؛ دوباره انتشار را بزنید.");
          return;
        }
        if (!readOnly) await save.mutateAsync({ id: version.id, graph });
        if (latestGraph.current !== graph) {
          setRunError("مسیر هنگام ذخیره تغییر کرد؛ دوباره بررسی و منتشر کنید.");
          return;
        }
        try {
          await publish.mutateAsync({ id: version.id });
        } catch (error) {
          const missing = (error as { response?: { data?: { confirm_missing?: string[] } } }).response?.data
            ?.confirm_missing;
          if (!missing || !window.confirm(missing.join("\n") + "\nانتشار با همین قالب را تأیید می‌کنید؟")) throw error;
          await publish.mutateAsync({ id: version.id, confirm_missing: true });
        }
      }
    } catch (error) {
      setRunError(errorMessage(error, "عملیات گردش‌کار انجام نشد؛ دوباره تلاش کنید."));
    }
  };
  const renderTransition = ({ row, index }: { row: WorkflowTransition; index: number }) => (
    <TransitionEditor
      key={`${row.code}-${index}`}
      row={row}
      graph={graph}
      meta={meta}
      fields={conditionFields}
      lookupValues={lookupValues}
      readOnly={readOnly}
      ticketRules={ticketRules}
      issues={issuesForTransition(shown, row.code)}
      onChange={(next) => {
        const enableOrderedExits =
          ticketRules && ((next.condition !== row.condition && next.condition) || (next.default && !row.default));
        setGraph({
          ...graph,
          steps: enableOrderedExits
            ? graph.steps.map((item) => (item.code === next.from ? { ...item, ordered_exits: true } : item))
            : graph.steps,
          transitions: graph.transitions.map((item, i) => (i === index ? next : item)),
        });
      }}
      onRemove={() => setGraph({ ...graph, transitions: graph.transitions.filter((_, i) => i !== index) })}
    />
  );
  return (
    <section className="workflow-definition" aria-label={definition.title}>
      <header className="workflow-definition-header">
        <div className="workflow-definition-title">
          <strong>{definition.title}</strong>
          <span className="workflow-definition-meta">
            <span className={`workflow-version-chip is-${version.status}`}>{statusLabel}</span>
            <span>{definition.kind === "fast_path" ? "مسیر کوتاه" : "مسیر عادی"}</span>
            <span>
              {definition.project
                ? `پروژه: ${meta.projects?.find((row) => row.id === definition.project)?.name || "پروژهٔ انتخاب‌شده"}`
                : "مسیر پیش‌فرض همهٔ پروژه‌ها"}
            </span>
            <span className={`workflow-version-chip is-${definition.is_active ? "published" : "retired"}`}>
              {definition.is_active ? "فعال" : "غیرفعال"}
            </span>
          </span>
        </div>
        <div className="workflow-definition-actions">
          {!readOnly && (
            <Button
              variant="secondary"
              disabled={save.isPending}
              onClick={() => void save.mutate({ id: version.id, graph })}
            >
              ذخیرهٔ پیش‌نویس
            </Button>
          )}
          {version.is_editable && canPublish && (
            <Button icon={Send} disabled={publish.isPending} onClick={() => void run("publish")}>
              انتشار برای همه
            </Button>
          )}
        </div>
      </header>
      <p className="workflow-intro">
        هر کارت یک مرحله از کار است: چه کسی آن را انجام می‌دهد، چقدر وقت دارد و با کدام دکمه کار به مرحلهٔ بعد می‌رود. برای
        تغییر هر مرحله روی «ویرایش» بزنید.
      </p>
      {!version.is_editable && (
        <p className="workflow-note" role="note">
          این نسخه {version.status === "published" ? "منتشر شده" : "بازنشسته است"} و فقط قابل مشاهده است. کارهای در
          جریان روی همین نسخه ادامه می‌دهند.
          {canDesign && !draft && (
            <Button
              variant="secondary"
              disabled={newDraft.isPending}
              onClick={async () => setVersionId((await newDraft.mutateAsync(definition.id)).id)}
            >
              ساخت نسخهٔ جدید برای ویرایش
            </Button>
          )}
        </p>
      )}
      <IssueList issues={generalIssues(shown)} />
      {runError && (
        <p role="alert" className="workflow-error-text">
          {runError}
        </p>
      )}
      {!readOnly && duplicateCodes.length > 0 && (
        <div className="workflow-settings">
          <p>
            این پیش‌نویس کدهای تکراری دارد. همهٔ مراحل حفظ می‌شوند؛ پس از یکتا کردن کدها، مسیر مراحلِ جداشده را مشخص کنید.
          </p>
          <Button variant="secondary" onClick={() => setGraph(deduplicateStepCodes(graph))}>
            یکتا کردن کدهای تکراری
          </Button>
        </div>
      )}
      {reportCurrent && issues && issues.length === 0 && (
        <p className="workflow-ok" role="status">
          همه‌چیز درست است؛ مشکلی پیدا نشد.
        </p>
      )}

      <ol className="workflow-flow" aria-label="مرحله‌های کار">
        {ordered.map((step, position) => {
          const stepIndex = graph.steps.indexOf(step);
          const open = openIndex === stepIndex;
          const problems = issuesForStep(shown, step.code);
          const outgoing = graph.transitions
            .map((row, index) => ({ row, index }))
            .filter(({ row }) => row.from === step.code);
          return (
            <li
              key={`step-${graph.steps.indexOf(step)}`}
              className={`workflow-card is-${step.type}${open ? " is-open" : ""}`}
            >
              <div className="workflow-card-summary">
                <span className="workflow-card-number" aria-hidden="true">
                  {step.type === "end" ? <CheckCircle2 size={18} /> : (position + 1).toLocaleString("fa-IR")}
                </span>
                <div className="workflow-card-text">
                  <h4>
                    {step.title || step.code}
                    <span className={`workflow-type-chip is-${step.type}`}>{STEP_TYPE_LABELS[step.type]}</span>
                    <code className="workflow-version-chip" dir="ltr">
                      {step.code}
                    </code>
                    {problems.length > 0 && (
                      <span className="workflow-card-problem">{problems.length.toLocaleString("fa-IR")} مشکل</span>
                    )}
                  </h4>
                  {step.type === "end" ? (
                    <p>کار در این مرحله تمام می‌شود.</p>
                  ) : (
                    <dl>
                      <div>
                        <dt>چه کسی</dt>
                        <dd>{assigneeText(step, meta)}</dd>
                      </div>
                      <div>
                        <dt>مهلت</dt>
                        <dd>{durationText(step.target_minutes)}</dd>
                      </div>
                    </dl>
                  )}
                  {outgoing.length > 0 && (
                    <ul className="workflow-card-buttons" aria-label="دکمه‌های این مرحله">
                      {outgoing.map(({ row }) => (
                        <li key={row.code} className={`is-${row.kind}`}>
                          <b>{row.label || row.code}</b>
                          <span>← {titleOf(row.to)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <button
                  type="button"
                  className="workflow-card-toggle"
                  aria-expanded={open}
                  onClick={() => setOpenIndex(open ? null : stepIndex)}
                >
                  {open ? "بستن" : readOnly ? "جزئیات" : "ویرایش"}
                </button>
              </div>
              {open && (
                <div className="workflow-card-body">
                  <StepEditor
                    step={step}
                    meta={meta}
                    readOnly={readOnly}
                    issues={problems}
                    otherStepCodes={graph.steps.filter((_, i) => i !== stepIndex).map((row) => row.code)}
                    onChange={(next) =>
                      setGraph({ ...graph, steps: graph.steps.map((row, i) => (i === stepIndex ? next : row)) })
                    }
                    onRename={(code) => {
                      const next = renameStep(graph, step.code, code, stepIndex);
                      if (next === graph) return;
                      setGraph(next);
                      setOpenIndex(stepIndex);
                    }}
                    onRemove={() => {
                      setGraph(removeStep(graph, step.code, stepIndex));
                      setOpenIndex(null);
                    }}
                  />
                  {ticketRules && (
                    <>
                      <WorkflowFieldActions
                        step={step}
                        fields={conditionFields}
                        lookups={lookupValues}
                        readOnly={readOnly}
                        onChange={(patch) =>
                          setGraph({
                            ...graph,
                            steps: graph.steps.map((row, i) => (i === stepIndex ? { ...row, ...patch } : row)),
                          })
                        }
                      />
                      {internal && step.type !== "end" && (
                        <label>
                          <input
                            type="checkbox"
                            checked={Boolean(step.attachment_required)}
                            disabled={readOnly}
                            onChange={(event) =>
                              setGraph({
                                ...graph,
                                steps: graph.steps.map((item, index) =>
                                  index === stepIndex ? { ...item, attachment_required: event.target.checked } : item
                                ),
                              })
                            }
                          />
                          نیاز به پیوست برای ادامه
                        </label>
                      )}
                      <fieldset className="workflow-step-editor" disabled={readOnly}>
                        <legend>شروط و خروجی‌ها</legend>
                        <ConditionEditor
                          label="شرط ورود به مرحله"
                          value={step.entry_condition}
                          fields={conditionFields}
                          lookupValues={lookupValues}
                          workflow
                          onChange={(entry_condition) =>
                            setGraph({
                              ...graph,
                              steps: graph.steps.map((row, i) => (i === stepIndex ? { ...row, entry_condition } : row)),
                            })
                          }
                        />
                        {step.type !== "end" && (
                          <label className="workflow-check">
                            <input
                              type="checkbox"
                              checked={Boolean(step.ordered_exits)}
                              onChange={(event) =>
                                setGraph({
                                  ...graph,
                                  steps: graph.steps.map((row, i) =>
                                    i === stepIndex ? { ...row, ordered_exits: event.target.checked } : row
                                  ),
                                })
                              }
                            />
                            اولین خروجی با شرط برقرار انتخاب شود
                          </label>
                        )}
                      </fieldset>
                    </>
                  )}
                  {step.type !== "end" && (
                    <section className="workflow-buttons-editor" aria-label={`دکمه‌های ${step.title}`}>
                      <h5>بعد از این مرحله چه می‌شود؟</h5>
                      <p className="workflow-muted">
                        هر دکمه، کار را به یک مرحله می‌فرستد. مثلاً «تأیید» به مرحلهٔ بعد و «رد» به پایان.
                      </p>
                      {outgoing.map((edge, index) => (
                        <div key={edge.row.code} className={ticketRules ? "workflow-orderable-transition" : undefined}>
                          {ticketRules && (
                            <OrderHandle
                              group="application/x-workflow-exit"
                              index={index}
                              length={outgoing.length}
                              disabled={readOnly}
                              move={(from, to) => {
                                const reordered = reorder(outgoing, from, to);
                                const byIndex = new Map(outgoing.map((item, i) => [item.index, reordered[i].row]));
                                setGraph({
                                  ...graph,
                                  transitions: graph.transitions.map((item, i) => byIndex.get(i) ?? item),
                                });
                              }}
                            />
                          )}
                          {renderTransition(edge)}
                        </div>
                      ))}
                      {!readOnly && graph.steps.length > 1 && (
                        <Button variant="secondary" icon={Plus} onClick={() => setPendingTransitionIndex(stepIndex)}>
                          افزودن دکمه
                        </Button>
                      )}
                      {!readOnly && pendingTransitionIndex === stepIndex && (
                        <TransitionCreationForm
                          graph={graph}
                          step={step}
                          meta={meta}
                          onCreate={(row) => {
                            setGraph({ ...graph, transitions: [...graph.transitions, row] });
                            setPendingTransitionIndex(null);
                          }}
                          onCancel={() => setPendingTransitionIndex(null)}
                        />
                      )}
                    </section>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {!readOnly && (
        <div className="workflow-add-step">
          <span>افزودن مرحله:</span>
          {(["start", "normal", "approval", "end"] as const).map((type) => (
            <Button
              key={type}
              variant="secondary"
              icon={Plus}
              disabled={type === "start" && graph.steps.some((step) => step.type === "start")}
              onClick={() => {
                const created = newStep(graph, type, meta.statuses?.[0]?.code || "", meta.assignee_policy);
                if (type === "normal" || type === "approval") {
                  setPendingStep(created);
                  return;
                }
                setGraph({ ...graph, steps: [...graph.steps, created] });
                setOpenIndex(graph.steps.length);
              }}
            >
              {type === "start"
                ? "شروع"
                : type === "normal"
                  ? "یک کار"
                  : type === "approval"
                    ? "یک تأیید"
                    : "پایان کار"}
            </Button>
          ))}
        </div>
      )}
      {!readOnly && pendingStep && (
        <StepInsertionForm
          key={pendingStep.code}
          graph={graph}
          step={pendingStep}
          onInsert={(index) => {
            const next = insertStepOnTransition(graph, pendingStep, index);
            if (next === graph) return;
            setGraph(next);
            setOpenIndex(graph.steps.length);
            setPendingStep(null);
          }}
          onCancel={() => setPendingStep(null)}
        />
      )}
      {orphans.length > 0 && (
        <section className="workflow-buttons-editor workflow-orphans" aria-label="دکمه‌های بدون مرحله">
          <h5>دکمه‌هایی که مرحله‌شان حذف شده</h5>
          <p className="workflow-muted">برای هر کدام مرحلهٔ مبدأ تازه‌ای انتخاب کنید یا آن را حذف کنید.</p>
          {orphans.map(renderTransition)}
        </section>
      )}

      <details className="workflow-test" open={!definition.is_active || undefined}>
        <summary>تنظیمات گردش‌کار</summary>
        <div className="workflow-test-body">
          <DefinitionSettings
            key={`${definition.id}-${definition.is_active}-${JSON.stringify(definition.settings)}`}
            definition={definition}
            meta={meta}
            readOnly={!canDesign}
            pending={update.isPending}
            onSave={(body) => update.mutate({ id: definition.id, ...body })}
          />
        </div>
      </details>
      <details className="workflow-test">
        <summary>
          <FlaskConical size={16} aria-hidden="true" />
          امتحان و بررسی پیش از انتشار
        </summary>
        <div className="workflow-test-body">
          <p className="workflow-muted">
            «بررسی» مشکلات مسیر را پیدا می‌کند. «امتحان» نشان می‌دهد کار برای یک فرد نمونه از چه مرحله‌هایی و با چه مسئولی
            می‌گذرد؛ چیزی واقعاً ثبت نمی‌شود.
          </p>
          <div className="workflow-toolbar">
            <Button variant="secondary" icon={CheckCircle2} disabled={!canDesign} onClick={() => void run("validate")}>
              بررسی مشکلات
            </Button>
            <SearchableSelect
              showLabel
              label="فرد نمونه"
              value={sampleSubject}
              onChange={setSampleSubject}
              options={[{ id: "", title: "بدون فرد" }, ...meta.members.map((row) => ({ id: row.id, title: row.name }))]}
            />
            {["ticket", "task"].includes(definition.entity) && (
              <>
                <div>
                  <label htmlFor={`workflow-sample-${version.id}`}>تیکت نمونه</label>
                  <OptionField
                    id={`workflow-sample-${version.id}`}
                    field={{
                      id: "ticket",
                      code: "ticket",
                      title: "تیکت نمونه",
                      kind: "select",
                      is_active: true,
                      binding: { field: "ticket" },
                      config: {},
                    }}
                    value={sampleTicket || null}
                    disabled={!canDesign}
                    invalid={false}
                    onChange={(value) => setSampleTicket(typeof value === "string" ? value : "")}
                    loadOptions={async (_field, search, page, _parent, selected, resolve) => {
                      if (resolve && selected?.length) {
                        const { data } = await api.get<EnginePage["results"][number]>(
                          `${enginePath(slug)}/entities/${definition.entity}/records/${selected[0]}/`
                        );
                        return { results: [{ id: data.id, title: data.title }], count: 1 };
                      }
                      const { data } = await api.get<EnginePage>(
                        `${enginePath(slug)}/entities/${definition.entity}/records/`,
                        {
                          params: { search, page, page_size: 30, subtype: definition.subtype || undefined },
                        }
                      );
                      return {
                        results: data.results.map((row) => ({
                          id: row.id,
                          title: `${row.number ?? ""} ${row.title}`.trim(),
                        })),
                        count: data.count,
                      };
                    }}
                  />
                </div>
                <SearchableSelect
                  showLabel
                  label="شروع پیش‌نمایش از"
                  value={sampleStep}
                  onChange={setSampleStep}
                  options={[
                    { id: "", title: "مرحلهٔ شروع" },
                    ...graph.steps.map((row) => ({ id: row.code, title: row.title })),
                  ]}
                />
              </>
            )}
            <Button variant="secondary" icon={FlaskConical} disabled={!canDesign} onClick={() => void run("simulate")}>
              امتحان مسیر
            </Button>
          </div>
          {reportCurrent && path && <SimulationResult path={path} />}
        </div>
      </details>
      <details className="workflow-versions">
        <summary>نسخه‌ها</summary>
        <div className="workflow-test-body">
          <SearchableSelect
            showLabel
            label="نسخهٔ در حال نمایش"
            value={version.id}
            onChange={setVersionId}
            options={versions.map((row) => ({
              id: row.id,
              title: `${versionLabel(row.number)} · ${{ draft: "پیش‌نویس", published: "منتشرشده", retired: "بازنشسته" }[row.status]}`,
            }))}
          />
        </div>
      </details>
    </section>
  );
}

export function WorkflowDesigner({ entity, subtype }: { entity: string; subtype?: string }) {
  const meta = useWorkflowMeta(entity, subtype);
  const definitions = useWorkflowDefinitions(entity);
  const { data: access } = useWorkspaceAccess();
  const [selected, setSelected] = useState("");
  if (meta.isLoading || definitions.isLoading) return <Skeleton rows={6} />;
  if (!meta.data || !access?.can("Workflow.View"))
    return <p role="status">برای مشاهدهٔ گردش‌کارها از مدیر سامانه دسترسی بگیرید.</p>;
  // Active first, then the standard path before the fast path, so the default selection is predictable.
  const scopedRows = (definitions.data || []).filter((row) => !subtype || row.subtype === subtype);
  // eslint-disable-next-line unicorn/no-array-sort -- The web app targets ES2022; sorting a copy preserves the cached definitions.
  const rows = [...scopedRows].sort(
    (a, b) => Number(b.is_active) - Number(a.is_active) || Number(a.kind !== "standard") - Number(b.kind !== "standard")
  );
  const current = rows.find((row) => row.id === selected) || rows[0];
  const canDesign = access.can("Workflow.Design");
  return (
    <div className="workflow-designer" dir="rtl">
      {rows.length > 1 && (
        <nav className="workflow-definition-tabs" aria-label="گردش‌کارهای این بخش">
          {rows.map((row) => (
            <button
              type="button"
              key={row.id}
              aria-pressed={row.id === current?.id}
              className={row.id === current?.id ? "is-active" : ""}
              onClick={() => setSelected(row.id)}
            >
              {row.title}
            </button>
          ))}
        </nav>
      )}
      {current ? (
        <DefinitionEditor
          key={current.id}
          definition={current}
          meta={meta.data}
          canDesign={canDesign}
          canPublish={access.can("Workflow.Publish")}
        />
      ) : (
        <EmptyState title="هنوز گردش‌کاری ندارد" description="با «گردش‌کار جدید» مسیر مرحله‌به‌مرحلهٔ این بخش را بسازید." />
      )}
      {canDesign && (
        <details className="workflow-create" open={!current || undefined}>
          <summary>
            <Plus size={16} aria-hidden="true" />
            گردش‌کار جدید
          </summary>
          <CreateWorkflowForm entity={entity} fixedSubtype={subtype} meta={meta.data} onCreated={setSelected} />
        </details>
      )}
    </div>
  );
}

export function WorkflowTargetDesigner({ targets }: { targets: { code: string; title: string }[] }) {
  const [selected, setSelected] = useState("");
  const target = targets.find((item) => item.code === selected) || targets[0];
  if (!target) return <p role="status">نوع رکوردِ این گردش‌کار هنوز تعریف نشده است.</p>;
  return (
    <>
      {targets.length > 1 && (
        <SearchableSelect
          showLabel
          label="گردش‌کار کدام نوع درخواست؟"
          value={target.code}
          onChange={setSelected}
          options={targets.map((item) => ({ id: item.code, title: item.title }))}
        />
      )}
      <WorkflowDesigner key={target.code} entity={target.code} />
    </>
  );
}
