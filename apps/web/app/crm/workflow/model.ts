/** Pure helpers of the workflow designer and record panel; no React, no network. */
import type {
  InstanceActions,
  StepRunView,
  StepType,
  ValidationIssue,
  WorkflowGraph,
  WorkflowStep,
  WorkflowTransition,
  WorkflowMeta,
} from "../api/workflow";
import type { FieldDefinition } from "../engine/api";

export function workflowConditionFields(
  fields: WorkflowMeta["fields"],
  library: FieldDefinition[],
  members: WorkflowMeta["members"] = [],
  roles: WorkflowMeta["roles"] = []
): FieldDefinition[] {
  const definitions = new Map(library.map((field) => [field.code, field]));
  return (fields || []).map((field) =>
    Object.assign(
      {
        id: field.code,
        config: {},
        lookup: null,
        relation_entity: null,
        is_active: true,
        help_text: "",
        placeholder: "",
        used_at: null,
        hidden_from_form: false,
        show_in_summary: false,
        searchable: false,
        filterable: false,
        table_visible: false,
      },
      definitions.get(field.code),
      field,
      !definitions.has(field.code) && field.kind === "user"
        ? { choices: members.map((member) => ({ id: member.id, title: member.name })) }
        : field.config?.provider === "workflow_requester_roles"
          ? { choices: roles.map((role) => ({ id: role.id, title: role.name })) }
          : {}
    )
  );
}

const digits = (value: number | string) => String(value).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]);

export const STEP_TYPE_LABELS: Record<StepType, string> = {
  start: "شروع",
  normal: "عادی",
  approval: "تأیید",
  end: "پایان",
};

export function splitMinutes(total?: number | null) {
  const value = Math.max(0, Math.round(total || 0));
  return { hours: Math.floor(value / 60), minutes: value % 60 };
}

export function joinMinutes(hours: number, minutes: number): number | null {
  const total = Math.max(0, Math.round(hours || 0)) * 60 + Math.max(0, Math.round(minutes || 0));
  return total > 0 ? total : null;
}

export function formatWorkingMinutes(total?: number | null) {
  if (total === null || total === undefined) return "";
  const { hours, minutes } = splitMinutes(total);
  const parts = [
    ...(hours ? [`${digits(hours)} ساعت`] : []),
    ...(minutes || !hours ? [`${digits(minutes)} دقیقه`] : []),
  ];
  return `${parts.join(" و ")} کاری`;
}

/** Labels shown next to the deadline of the current step. */
export function deadlineBadges(run: StepRunView | null | undefined) {
  if (!run || !run.target_at) return [];
  const badges: { id: string; label: string; tone: "warning" | "danger" | "muted" }[] = [];
  if (run.paused) badges.push({ id: "paused", label: "متوقف", tone: "muted" });
  if (run.overdue) badges.push({ id: "overdue", label: "دیرکرد", tone: "danger" });
  else if (run.near_due) badges.push({ id: "near_due", label: "نزدیک موعد", tone: "warning" });
  return badges;
}

/** Which action groups the panel renders. Only server-granted actions ever appear. */
export function visibleActions(actions: InstanceActions | undefined) {
  if (!actions) return [];
  const result: string[] = [];
  if (actions.transitions.length) result.push("transitions");
  if (actions.can_contact_resolve) result.push("contact");
  if (actions.can_to_standard) result.push("to_standard");
  if (actions.can_pause) result.push("pause");
  if (actions.can_resume) result.push("resume");
  if (actions.can_report_delay) result.push("delay");
  if (actions.can_request_extension) result.push("extension");
  if (actions.can_decide_extension) result.push("decide_extension");
  if (actions.can_reassign) result.push("reassign");
  if (actions.can_migrate) result.push("migrate");
  return result;
}

export function reasonError(text: string, required: boolean) {
  if (!required) return "";
  return text.trim() ? "" : "ثبت دلیل الزامی است.";
}

export function delayReportErrors(input: { reason: string; progress: string; expected_at: string }, now = Date.now()) {
  return [
    ...(input.reason.trim() ? [] : ["دلیل دیرکرد را بنویسید."]),
    ...(input.progress.trim() ? [] : ["وضعیت پیشرفت کار را بنویسید."]),
    ...(input.expected_at ? [] : ["زمان مورد انتظار برای پایان را انتخاب کنید."]),
    ...(input.expected_at && Date.parse(input.expected_at) <= now ? ["زمان مورد انتظار باید در آینده باشد."] : []),
  ];
}

export function extensionErrors(
  input: { mode: "minutes" | "moment"; hours: number; minutes: number; target_at: string; reason: string },
  current?: string | null
) {
  const errors: string[] = [];
  if (input.mode === "minutes" && !joinMinutes(input.hours, input.minutes)) errors.push("مدت تمدید را وارد کنید.");
  if (input.mode === "moment") {
    if (!input.target_at) errors.push("مهلت جدید را انتخاب کنید.");
    else if (current && Date.parse(input.target_at) <= Date.parse(current))
      errors.push("مهلت جدید باید بعد از مهلت فعلی باشد.");
  }
  if (!input.reason.trim()) errors.push("دلیل تمدید را بنویسید.");
  return errors;
}

export function contactErrors(
  input: { channel: string; contact_name: string; contact_at: string; summary: string; outcome: string },
  now = Date.now()
) {
  return [
    ...(input.channel ? [] : ["کانال تماس را انتخاب کنید."]),
    ...(input.contact_name.trim() ? [] : ["نام مخاطب را بنویسید."]),
    ...(input.contact_at ? [] : ["زمان تماس را انتخاب کنید."]),
    ...(input.contact_at && Date.parse(input.contact_at) > now ? ["زمان تماس نمی‌تواند در آینده باشد."] : []),
    ...(input.summary.trim() ? [] : ["خلاصهٔ گفتگو را بنویسید."]),
    ...(input.outcome.trim() ? [] : ["نتیجهٔ تماس را بنویسید."]),
  ];
}

export function uniqueCode(prefix: string, taken: string[]) {
  let index = taken.length + 1;
  while (taken.includes(`${prefix}${index}`)) index += 1;
  return `${prefix}${index}`;
}

export function availableStepCode(requested: string, taken: string[]) {
  const used = new Set(taken);
  if (!used.has(requested)) return requested;
  let suffix = 2;
  while (used.has(`${requested}_${suffix}`)) suffix += 1;
  return `${requested}_${suffix}`;
}

export function duplicateStepCodes(graph: WorkflowGraph) {
  const seen = new Set<string>();
  const repeated = new Set<string>();
  for (const step of graph.steps) {
    if (seen.has(step.code)) repeated.add(step.code);
    seen.add(step.code);
  }
  return [...repeated];
}

/** Repair draft identities without guessing which extra approval an existing edge meant. */
export function deduplicateStepCodes(graph: WorkflowGraph): WorkflowGraph {
  if (!duplicateStepCodes(graph).length) return graph;
  const reserved = graph.steps.map((step) => step.code);
  const seen = new Set<string>();
  return {
    ...graph,
    steps: graph.steps.map((step) => {
      const code = seen.has(step.code) ? availableStepCode(step.code, reserved) : step.code;
      seen.add(step.code);
      reserved.push(code);
      return code === step.code ? step : { ...step, code };
    }),
  };
}

export const isLeaveAssignmentPolicy = (policy: WorkflowMeta["assignee_policy"]) =>
  policy === "organizational_roles" || policy === "organizational_roles_or_users";

export function changeStepType(
  step: WorkflowStep,
  type: StepType,
  policy: WorkflowMeta["assignee_policy"] = "general"
): WorkflowStep {
  const next = { ...step, type };
  if (type === "end") return { ...next, assignee: { type: "none" }, target_minutes: null };
  if (isLeaveAssignmentPolicy(policy)) {
    if (type === "start") return { ...next, assignee: { type: "subject" }, target_minutes: null };
    return {
      ...next,
      assignee: step.assignee.type === "role" || step.assignee.type === "user" ? step.assignee : { type: "role" },
    };
  }
  if (step.assignee.type === "none")
    return { ...next, assignee: { type: type === "approval" ? "direct_manager" : "subject" } };
  return next;
}

export function newStep(
  graph: WorkflowGraph,
  type: StepType = "normal",
  status = "",
  policy: WorkflowMeta["assignee_policy"] = "general"
): WorkflowStep {
  return changeStepType(
    {
      code: uniqueCode(
        "step_",
        graph.steps.map((step) => step.code)
      ),
      title: type === "start" ? "شروع" : type === "end" ? "پایان" : type === "approval" ? "تأیید" : "مرحلهٔ جدید",
      type,
      status_code: status,
      assignee: { type: type === "approval" ? "direct_manager" : type === "end" ? "none" : "subject" },
      target_minutes: null,
      required_fields: [],
      editable_fields: [],
      pause: {},
    },
    type,
    policy
  );
}

export function newTransition(graph: WorkflowGraph, from: string, to: string): WorkflowTransition {
  return {
    code: uniqueCode(
      "move_",
      graph.transitions.map((row) => row.code)
    ),
    from,
    to,
    kind: "advance",
    label: "ادامه",
  };
}

/** Insert on an explicitly selected edge, preserving its condition and decision. */
export function insertStepOnTransition(
  graph: WorkflowGraph,
  step: WorkflowStep,
  transitionIndex: number
): WorkflowGraph {
  const edge = graph.transitions[transitionIndex];
  if (
    !edge ||
    edge.from === edge.to ||
    !["advance", "approve", "end"].includes(edge.kind) ||
    !["normal", "approval"].includes(step.type) ||
    duplicateStepCodes(graph).length ||
    stepCodeProblem(
      step.code,
      graph.steps.map((row) => row.code)
    ) ||
    !graph.steps.some((row) => row.code === edge.from && row.type !== "end") ||
    !graph.steps.some((row) => row.code === edge.to)
  )
    return graph;
  const next = newTransition(graph, step.code, edge.to);
  if (step.type === "approval") {
    next.kind = "approve";
    next.label = "تأیید";
  }
  return {
    steps: [...graph.steps, step],
    transitions: [
      ...graph.transitions.map((row, index) => (index === transitionIndex ? { ...row, to: step.code } : row)),
      next,
    ],
  };
}

/** Rename a step code everywhere it is referenced. */
export function stepCodeProblem(code: string, otherCodes: string[] = []) {
  if (!code) return "کد مرحله را وارد کنید.";
  if (!/^[\w-]+$/.test(code)) return "کد مرحله فقط شامل حروف انگلیسی، عدد، خط تیره و زیرخط است.";
  if (otherCodes.includes(code)) return "این کد برای مرحلهٔ دیگری ثبت شده است؛ کد یکتا انتخاب کنید.";
  return "";
}

export function renameStep(
  graph: WorkflowGraph,
  from: string,
  to: string,
  index = graph.steps.findIndex((step) => step.code === from)
): WorkflowGraph {
  if (
    graph.steps[index]?.code !== from ||
    stepCodeProblem(
      to,
      graph.steps.filter((_, i) => i !== index).map((step) => step.code)
    )
  )
    return graph;
  const sharedCode = graph.steps.some((step, i) => i !== index && step.code === from);
  return {
    steps: graph.steps.map((step, i) => (i === index ? { ...step, code: to } : step)),
    // A legacy duplicate has ambiguous links. Keep those links on the original code for explicit review.
    transitions: sharedCode
      ? graph.transitions
      : graph.transitions.map((row) => ({
          ...row,
          from: row.from === from ? to : row.from,
          to: row.to === from ? to : row.to,
        })),
  };
}

export function removeStep(
  graph: WorkflowGraph,
  code: string,
  index = graph.steps.findIndex((step) => step.code === code)
): WorkflowGraph {
  if (graph.steps[index]?.code !== code) return graph;
  const steps = graph.steps.filter((_, i) => i !== index);
  return {
    steps,
    transitions: steps.some((step) => step.code === code)
      ? graph.transitions
      : graph.transitions.filter((row) => row.from !== code && row.to !== code),
  };
}

/**
 * Instant checks while editing; the server's «بررسی» report is authoritative and
 * also checks statuses, fields, roles and conditions.
 */
export function localIssues(graph: WorkflowGraph): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const codes = new Set(graph.steps.map((step) => step.code));
  const starts = graph.steps.filter((step) => step.type === "start");
  for (const code of duplicateStepCodes(graph))
    issues.push({ step: null, transition: null, message: `کد مرحلهٔ «${code}» تکراری است.` });
  if (starts.length !== 1)
    issues.push({ step: null, transition: null, message: "گردش‌کار باید دقیقاً یک مرحلهٔ شروع داشته باشد." });
  if (!graph.steps.some((step) => step.type === "end"))
    issues.push({ step: null, transition: null, message: "گردش‌کار دست‌کم یک مرحلهٔ پایان لازم دارد." });
  for (const step of graph.steps) {
    if (!step.code.trim()) issues.push({ step: step.code, transition: null, message: "هر مرحله باید کد داشته باشد." });
    if (step.type !== "end" && !graph.transitions.some((row) => row.from === step.code))
      issues.push({
        step: step.code,
        transition: null,
        message: `مرحلهٔ «${step.title || step.code}» انتقال خروجی ندارد و فرایند در آن گیر می‌کند.`,
      });
    if (step.target_minutes !== null && step.target_minutes !== undefined && step.target_minutes <= 0)
      issues.push({ step: step.code, transition: null, message: `مدت هدف مرحلهٔ «${step.title}» باید مثبت باشد.` });
  }
  for (const row of graph.transitions) {
    if (!codes.has(row.from) || !codes.has(row.to))
      issues.push({
        step: null,
        transition: row.code,
        message: `مبدأ یا مقصد انتقال «${row.label || row.code}» مرحلهٔ موجودی نیست.`,
      });
    if (row.auto && (row.kind === "reject" || row.kind === "return"))
      issues.push({
        step: null,
        transition: row.code,
        message: `انتقال «${row.label || row.code}» دلیل لازم دارد و نمی‌تواند خودکار باشد.`,
      });
  }
  return issues;
}

export const issuesForStep = (issues: ValidationIssue[], code: string) => issues.filter((row) => row.step === code);
export const issuesForTransition = (issues: ValidationIssue[], code: string) =>
  issues.filter((row) => row.transition === code);
export const generalIssues = (issues: ValidationIssue[]) => issues.filter((row) => !row.step && !row.transition);

/** Steps in reading order: breadth-first from the start step, then any unreachable ones. */
export function orderedPath(graph: WorkflowGraph) {
  const start = graph.steps.find((step) => step.type === "start");
  const seen: string[] = [];
  const queue = start ? [start.code] : [];
  while (queue.length) {
    const code = queue.shift()!;
    if (seen.includes(code)) continue;
    seen.push(code);
    for (const row of graph.transitions)
      if (row.from === code && row.kind !== "return" && !seen.includes(row.to)) queue.push(row.to);
  }
  return [
    ...seen.flatMap((code) => graph.steps.filter((step) => step.code === code)),
    ...graph.steps.filter((step) => !seen.includes(step.code)),
  ];
}

export const TIMELINE_LABELS: Record<string, string> = {
  start: "شروع فرایند",
  advance: "ادامه",
  approve: "تأیید",
  reject: "رد",
  return: "بازگشت برای اصلاح",
  refer: "ارجاع",
  end: "پایان",
  auto: "انتقال خودکار",
  reassign: "ارجاع مدیریتی",
  pause: "توقف",
  resume: "ازسرگیری",
  delay_report: "گزارش دیرکرد",
  extension: "درخواست تمدید",
  extension_approved: "تأیید تمدید",
  extension_rejected: "رد تمدید",
  to_standard: "انتقال به مسیر عادی",
  migrate: "انتقال به نسخهٔ دیگر",
  error: "خطای گردش‌کار",
  remind: "یادآوری مهلت",
};

export const versionLabel = (number: number) => `نسخهٔ ${digits(number)}`;
export { digits as persianDigits };
