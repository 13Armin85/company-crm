/** Ticket 5 API: deadline card, target, extension, delay, contact, referral, history and routing rules.
 * The server re-checks every permission; the UI only mirrors the `can` / `why` flags it returns. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Condition } from "@plane/ui";
import type { WorkingClock } from "../types";
import { api, toastError, toastSuccess, unwrap, useSlug } from "./client";

export type DeadlineState = "none" | "not_started" | "running" | "near_due" | "overdue" | "closed" | "paused";
export type WorkCategory = "todo" | "in_progress" | "done" | "unknown";
export type CalendarSource = "person" | "exception" | "team" | "company" | null;

export interface TicketExtension {
  id: string;
  status: "pending" | "approved" | "rejected";
  status_title: string;
  minutes: number | null;
  reason: string;
  decision_reason: string;
  previous_target_at: string | null;
  previous_target_text: string;
  requested_target_at: string | null;
  requested_target_text: string;
  requested_by: string;
  approver: string;
  decided_by: string;
  decided_at: string | null;
  created_at: string | null;
}

export interface TicketDelayReport {
  id: string;
  reason: string;
  progress: string;
  expected_at: string | null;
  expected_text: string;
  target_at: string | null;
  reporter: string;
  created_at: string | null;
}

export interface TicketDeadline {
  duration_spec?: { days: number; hours: number } | null;
  clock?: WorkingClock | null;
  clock_mode?: string;
  stopped_at?: string | null;
  clock_started_at?: string | null;
  server_now?: string;
  state: DeadlineState;
  category: WorkCategory;
  category_title: string;
  target_minutes: number | null;
  due_date?: string | null;
  start_date?: string;
  duration_days?: number | null;
  target_origin: "ticket" | "type" | null;
  ticket_minutes: number | null;
  type_minutes: number | null;
  total_minutes: number | null;
  started_at: string | null;
  started_text: string;
  target_at: string | null;
  target_text: string;
  remaining_minutes: number | null;
  overdue_minutes: number;
  spent_minutes: number | null;
  calendar: { source: CalendarSource; label: string; help: string; source_id: string | null; builtin: boolean };
  overdue_flagged_at: string | null;
  pending_extension: TicketExtension | null;
  extensions: TicketExtension[];
  last_delay_report: TicketDelayReport | null;
  delay_report_needed: boolean;
  can: { set_target: boolean; request_extension: boolean; report_delay: boolean; decide_extension: boolean };
  why: { request_extension: string; report_delay: string };
}

export interface ReferralStep {
  id: string;
  outcome: "assigned" | "queued" | "referred";
  method: string;
  rule: string;
  to: string;
  to_id: string | null;
  by: string;
  reason: string;
  details?: { progress_percent?: number | null };
  response: "" | "pending" | "accepted" | "rejected" | "forwarded";
  response_title: string;
  response_reason: string;
  responded_at: string | null;
  created_at: string | null;
  created_text: string;
}

export interface TicketDetails {
  customers?: { id: string; title: string; entity?: string }[];
  creator: string;
  type: string | null;
  project: string | null;
  priority: string;
  due_date: string | null;
  estimate: string | number | null;
  labels: string[];
  parent: { id: string; name: string } | null;
  parent_hidden: boolean;
  children: { id: string; name: string }[];
}

export interface TicketStatusOption {
  id: string;
  title: string;
  category: WorkCategory;
}

export interface TicketCard {
  completion?: TicketCompletion;
  phone_period?: { ticket_date?: string | null; date: string | null; from: string | null; to: string | null } | null;
  id: string;
  revision?: number;
  progress_percent?: number;
  due_date?: string | null;
  title?: string;
  number?: string;
  status?: {
    field: string | null;
    current: string | null;
    category: WorkCategory;
    options: TicketStatusOption[];
    can_change: boolean;
    why: string;
    workflow_managed?: boolean;
    hidden_in_form?: boolean;
    referral_routes?: {
      code: string;
      title: string;
      status: string | null;
      status_title: string;
      reason_required?: boolean;
    }[];
  };
  details: TicketDetails;
  deadline: TicketDeadline;
  referrals: ReferralStep[];
  active_referral: { id: string; to_id: string; to: string; by: string; reason: string; mine: boolean } | null;
  read_only: boolean;
  contact_channels: { code: string; title: string }[];
  referral_targets?: string[];
  production_targets?: string[];
  can: {
    refer: boolean;
    contact: boolean;
    reclaim?: boolean;
    replace_referral?: boolean;
    refer_with_deadline?: boolean;
  };
  /** Ticket 7: submitted through the customer portal. */
  portal?: boolean;
}

export interface WorkPeriodInput {
  id?: string;
  date: string;
  from: string;
  to: string;
  performer_id: string;
  note: string;
}

export interface WorkPeriod extends WorkPeriodInput {
  performer: string;
  seconds: number;
}

export interface RecordedWork {
  rows: WorkPeriod[];
  seconds: number;
  started_at: string;
  ended_at: string;
  created_at: string;
  recorded_at: string;
  recorded_by: string;
  note: string;
  late_reason: string;
  late: boolean;
  late_seconds: number;
  workflow_message: string;
  previous_timer_seconds?: number | null;
}

export interface TicketCompletion {
  can_record: boolean;
  can_correct: boolean;
  why: string;
  revision: number;
  today: string;
  default_performer: string;
  performers: { id: string; name: string }[];
  work: RecordedWork | null;
}

export interface WorkCompletionPreview {
  rows: (WorkPeriod & { index: number })[];
  seconds: number;
  errors: Record<string, string>;
  deductions: Record<string, Record<string, number>>;
  warnings: { date: string; performer: string }[];
  started_at: string | null;
  ended_at: string | null;
  late: boolean;
}

export interface HistoryEvent {
  id: string;
  type: string;
  kind: string;
  field: string;
  before: unknown;
  after: unknown;
  before_label?: string | null;
  after_label?: string | null;
  metadata: Record<string, unknown>;
  reason: string;
  actor: string;
  created_at: string | null;
  created_text: string;
}

export interface ExtensionPreview {
  current_target_at: string;
  current_target_text: string;
  requested_target_at: string;
  requested_target_text: string;
  minutes: number;
  approver: { id: string; name: string; relation: string };
  recipients?: { id: string; name: string }[];
}

export interface InboxExtension extends TicketExtension {
  issue_number: string;
  issue_id: string;
  issue_name: string;
  history: TicketExtension[];
}

const base = (slug: string, id: string) => `/api/workspaces/${slug}/tickets/${id}/`;

export function useTicketCompletion(id: string) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["ticket-completion", slug, id],
    enabled: Boolean(slug && id),
    queryFn: async ({ signal }) => (await api.get<TicketCompletion>(`${base(slug, id)}completion/`, { signal })).data,
  });
}

export function useWorkCompletionPreview(id: string, rows: WorkPeriodInput[], correct: boolean, enabled: boolean) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["work-completion-preview", slug, id, correct, rows],
    enabled: Boolean(slug && id && enabled),
    retry: false,
    queryFn: async ({ signal }) =>
      (
        await api.post<WorkCompletionPreview>(
          `${base(slug, id)}completion/`,
          { action: "preview", rows, correct },
          { signal }
        )
      ).data,
  });
}

export function useSaveWorkCompletion(id: string) {
  const slug = useSlug() ?? "";
  const query = useQueryClient();
  return useMutation({
    mutationFn: async (body: {
      action: "record" | "correct";
      rows: WorkPeriodInput[];
      revision: number;
      note: string;
      late_reason: string;
      reason: string;
    }) => (await api.post<{ work: RecordedWork }>(`${base(slug, id)}completion/`, body)).data,
    onSuccess: async () => {
      const prefixes = [
        "ticket-completion",
        "ticket-core",
        "ticket-history",
        "work-completion-preview",
        "entity-engine",
        "issues",
        "task-history",
        "tasks-table",
        "workflow-inbox",
        "workflow-record",
        "workflow-instances",
        "daily-day",
        "daily-options",
        "daily-team",
        "report-run",
        "dashboard-team",
        "ticket-action-center",
      ];
      await Promise.all(prefixes.map((prefix) => query.invalidateQueries({ queryKey: [prefix, slug] })));
      toastSuccess("انجام کار ثبت شد");
    },
  });
}

export const ticketKey = (slug: string, id: string) => ["ticket-core", slug, id];

export function useTicketCard(id: string, enabled = true) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ticketKey(slug, id),
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
    enabled: Boolean(slug && id) && enabled,
    queryFn: async ({ signal }) => (await api.get<TicketCard>(`${base(slug, id)}core/`, { signal })).data,
  });
}

export function useTicketHistory(id: string, kind: string) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["ticket-history", slug, id, kind],
    enabled: Boolean(slug && id),
    queryFn: async ({ signal }) =>
      (await api.get<HistoryEvent[]>(`${base(slug, id)}history/`, { params: kind ? { kind } : {}, signal })).data,
  });
}

function useTicketMutation<TBody, TResult = unknown>(
  id: string,
  path: (slug: string) => string,
  messages: { success: string; error: string }
) {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: TBody) => (await api.post<TResult>(path(slug), body)).data,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["ticket-core", slug, id] });
      void client.invalidateQueries({ queryKey: ["ticket-history", slug, id] });
      void client.invalidateQueries({ queryKey: ["entity-engine", slug] });
      void client.invalidateQueries({ queryKey: ["issues", slug] });
      void client.invalidateQueries({ queryKey: ["task-history", slug] });
      void client.invalidateQueries({ queryKey: ["dashboard-team", slug] });
      void client.invalidateQueries({ queryKey: ["ticket-extension-inbox", slug] });
      void client.invalidateQueries({ queryKey: ["workflow-inbox", slug] });
      void client.invalidateQueries({ queryKey: ["workflow-record", slug] });
      void client.invalidateQueries({ queryKey: ["workflow-instances", slug] });
      void client.invalidateQueries({ queryKey: ["ticket-action-center", slug] });
      toastSuccess(messages.success);
    },
    onError: (error) => {
      void client.invalidateQueries({ queryKey: ["ticket-core", slug, id] });
      toastError(error, messages.error);
    },
  });
}

export const useReclaimTicket = (id: string) =>
  useTicketMutation<Record<string, never>, TicketCard>(id, (slug) => `${base(slug, id)}reclaim/`, {
    success: "تیکت پس گرفته شد",
    error: "پس گرفتن تیکت انجام نشد",
  });

export const useSetTicketTarget = (id: string) =>
  useTicketMutation<{
    minutes?: number | null;
    duration?: { days: number; hours: number };
    reason: string;
    due_date?: string | null;
    start_date?: string | null;
    days?: number;
  }>(id, (slug) => `${base(slug, id)}target/`, {
    success: "مدت هدف ذخیره شد",
    error: "تغییر مدت هدف انجام نشد",
  });

export const useSetTicketParent = (id: string) =>
  useTicketMutation<{ parent_id: string | null }>(id, (slug) => `${base(slug, id)}parent/`, {
    success: "تیکت والد ذخیره شد",
    error: "تغییر تیکت والد انجام نشد",
  });

/** Status goes through the normal record save: permissions, workflow lock and history stay the server's. */
export function useChangeTicketStatus(id: string) {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ field, value, revision }: { field: string; value: string; revision?: number }) => {
      const path = `/api/workspaces/${slug}/engine/entities/ticket/records/${id}/`;
      return (await api.patch(path, { revision, values: { [field]: value } })).data;
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["ticket-core", slug, id] });
      void client.invalidateQueries({ queryKey: ["ticket-history", slug, id] });
      void client.invalidateQueries({ queryKey: ["entity-engine", slug] });
      void client.invalidateQueries({ queryKey: ["issues", slug] });
      void client.invalidateQueries({ queryKey: ["task-history", slug] });
      void client.invalidateQueries({ queryKey: ["dashboard-team", slug] });
      toastSuccess("وضعیت تغییر کرد");
    },
    onError: (error) => toastError(error, "تغییر وضعیت انجام نشد"),
  });
}

export const useRequestExtension = (id: string) =>
  useTicketMutation<{
    minutes?: number;
    duration?: { days: number; hours: number };
    reason: string;
    recipient_ids?: string[];
  }>(id, (slug) => `${base(slug, id)}extension/`, {
    success: "درخواست تمدید برای مدیر فرستاده شد",
    error: "ثبت درخواست تمدید انجام نشد",
  });

export const useDelayReport = (id: string) =>
  useTicketMutation<{ reason: string; progress: string; expected_at: string }>(
    id,
    (slug) => `${base(slug, id)}delay-report/`,
    { success: "گزارش تأخیر ثبت شد", error: "ثبت گزارش تأخیر انجام نشد" }
  );

export const useContactResolve = (id: string) =>
  useTicketMutation<{
    channel: string;
    contact_name: string;
    contact_at?: string;
    summary: string;
    resolved: boolean;
    notify_customer?: boolean;
    customer_id?: string;
    activity_kind?: "support" | "phone";
    starts_at?: string;
    ends_at?: string;
    confirm_activity?: boolean;
  }>(id, (slug) => `${base(slug, id)}contact/`, { success: "تماس ثبت شد", error: "ثبت تماس انجام نشد" });

export const useReferTicket = (id: string) =>
  useTicketMutation<{
    user_id: string;
    reason: string;
    revision?: number;
    workflow_transition?: string;
    status?: string;
    due_date?: string | null;
    start_date?: string | null;
    days?: number;
    target_minutes?: number;
    target_duration?: { days: number; hours: number };
    set_deadline?: boolean;
  }>(id, (slug) => `${base(slug, id)}refer/`, {
    success: "تیکت ارجاع شد",
    error: "ارجاع انجام نشد",
  });

export const useRespondReferral = (id: string) =>
  useTicketMutation<{
    action: "accept" | "reject" | "forward";
    revision?: number;
    reason?: string;
    user_id?: string;
    workflow_transition?: string;
    status?: string;
    due_date?: string | null;
    start_date?: string | null;
    days?: number;
    target_minutes?: number;
  }>(id, (slug) => `${base(slug, id)}referral/respond/`, {
    success: "پاسخ ارجاع ثبت شد",
    error: "پاسخ به ارجاع انجام نشد",
  });

export const useDecideTicketExtension = (id: string) => {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: {
      extensionId: string;
      approve: boolean;
      reason?: string;
      minutes?: number;
      duration?: { days: number; hours: number };
    }) =>
      (
        await api.post(`/api/workspaces/${slug}/ticket-extensions/${body.extensionId}/decide/`, {
          approve: body.approve,
          reason: body.reason ?? "",
          ...(body.minutes !== undefined ? { minutes: body.minutes } : {}),
          ...(body.duration ? { duration: body.duration } : {}),
        })
      ).data,
    onSuccess: (_data, body) => {
      void client.invalidateQueries({ queryKey: ["ticket-core", slug, id] });
      void client.invalidateQueries({ queryKey: ["ticket-history", slug, id] });
      void client.invalidateQueries({ queryKey: ["ticket-extension-inbox", slug] });
      void client.invalidateQueries({ queryKey: ["ticket-extension-review", slug] });
      void client.invalidateQueries({ queryKey: ["workflow-inbox", slug] });
      void client.invalidateQueries({ queryKey: ["dashboard-team", slug] });
      for (const key of ["issues", "entity-engine", "dashboard-widget", "ticket-action-center"])
        void client.invalidateQueries({ queryKey: [key, slug] });
      toastSuccess(body.approve ? "تمدید تأیید شد" : "تمدید رد شد");
    },
    onError: (error) => toastError(error, "ثبت تصمیم تمدید انجام نشد"),
  });
};

export function useExtensionPreview(
  id: string,
  minutes: number | null,
  enabled: boolean,
  recipients?: string[],
  duration?: { days: number; hours: number }
) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["ticket-extension-preview", slug, id, minutes, recipients ?? null, duration ?? null],
    enabled: Boolean(slug && id && minutes && minutes > 0) && enabled,
    retry: false,
    queryFn: async ({ signal }) =>
      (
        await api.post<ExtensionPreview>(
          `${base(slug, id)}extension/preview/`,
          { ...(duration ? { duration } : { minutes }), ...(recipients ? { recipient_ids: recipients } : {}) },
          { signal }
        )
      ).data,
  });
}

export function useTicketExtensionInbox(enabled = true, status = "pending") {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["ticket-extension-inbox", slug, status],
    enabled: Boolean(slug) && enabled,
    staleTime: 10000,
    refetchInterval: enabled ? 20000 : false,
    refetchIntervalInBackground: false,
    queryFn: async ({ signal }) =>
      (
        await api.get<InboxExtension[]>(`/api/workspaces/${slug}/ticket-extensions/inbox/`, {
          signal,
          params: { status },
        })
      ).data,
  });
}

export function useTicketExtensionReview(extensionId: string) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["ticket-extension-review", slug, extensionId],
    enabled: Boolean(slug && extensionId),
    retry: false,
    queryFn: async ({ signal }) =>
      (
        await api.get<{ id: string; title: string; number: string; extension: TicketExtension; can_decide: boolean }>(
          `/api/workspaces/${slug}/ticket-extensions/${extensionId}/decide/`,
          { signal }
        )
      ).data,
  });
}

// ---------------------------------------------------------------- routing rules (ن۸)

export type RoutingMethod = "manager" | "user" | "group" | "round_robin" | "least_loaded";

export interface RoutingConditions {
  type_ids?: string[];
  priorities?: string[];
  customer_ids?: string[];
  project_ids?: string[];
  unit_ids?: string[];
  expression?: Condition | null;
}

export interface RoutingRule {
  id: string;
  name: string;
  unit_id: string | null;
  unit_title: string;
  required_role_id: string | null;
  role_name: string;
  is_active: boolean;
  position: number;
  conditions: RoutingConditions;
  method: RoutingMethod;
  method_title: string;
  target_user_id: string | null;
  target_user_name: string;
  member_ids: string[];
  shadowed_by: string | null;
}

export interface RoutingPreview {
  rule: { id: string; name: string; method: RoutingMethod; method_title: string } | null;
  user: { id: string; name: string } | null;
  queued: boolean;
  reason: string;
  skipped_rules: { rule: string; failed: string[] }[];
}

const rulesUrl = (slug: string) => `/api/workspaces/${slug}/organization/routing-rules/`;

export function useRoutingRules(enabled = true) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["routing-rules-ordered", slug],
    enabled: Boolean(slug) && enabled,
    queryFn: async ({ signal }) => unwrap<RoutingRule[]>((await api.get(rulesUrl(slug), { signal })).data),
  });
}

export function useSaveRoutingRule() {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (rule: Partial<RoutingRule>) => {
      const body = {
        name: rule.name,
        unit_id: rule.unit_id || null,
        required_role_id: rule.required_role_id || null,
        is_active: rule.is_active,
        position: rule.position,
        conditions: rule.conditions ?? {},
        method: rule.method,
        target_user_id: rule.target_user_id || null,
        member_ids: rule.member_ids ?? [],
      };
      return rule.id
        ? (await api.patch<RoutingRule>(`${rulesUrl(slug)}${rule.id}/`, body)).data
        : (await api.post<RoutingRule>(rulesUrl(slug), body)).data;
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["routing-rules-ordered", slug] });
      void client.invalidateQueries({ queryKey: ["ticket-routing-rules", slug] });
      toastSuccess("قاعدهٔ ارجاع ذخیره شد");
    },
    onError: (error) => toastError(error, "ذخیرهٔ قاعدهٔ ارجاع انجام نشد"),
  });
}

export function useReorderRoutingRules() {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (ids: string[]) =>
      (await api.post<{ ids: string[]; shadowed: Record<string, string> }>(`${rulesUrl(slug)}order/`, { ids })).data,
    onSuccess: () => void client.invalidateQueries({ queryKey: ["routing-rules-ordered", slug] }),
    onError: (error) => toastError(error, "تغییر ترتیب قواعد انجام نشد"),
  });
}

export function usePreviewRouting() {
  const slug = useSlug() ?? "";
  return useMutation({
    mutationFn: async (issueId: string) =>
      (await api.post<RoutingPreview>(`${rulesUrl(slug)}preview/`, { issue_id: issueId })).data,
    onError: (error) => toastError(error, "آزمایش قاعده انجام نشد"),
  });
}

// ---------------------------------------------------------------- ticket types (type default target, ن۲)

export interface TicketTypeRow {
  id: string;
  name: string;
  target_minutes: number | null;
  can_set_target: boolean;
  can_reorder?: boolean;
}

export function useTicketTypes(enabled = true) {
  const slug = useSlug() ?? "";
  return useQuery({
    queryKey: ["ticket-types", slug],
    enabled: Boolean(slug) && enabled,
    queryFn: async ({ signal }) =>
      (await api.get<TicketTypeRow[]>(`/api/workspaces/${slug}/ticket-types/`, { signal })).data,
  });
}

export function useReorderTicketTypes() {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (order: string[]) =>
      (await api.patch<TicketTypeRow[]>(`/api/workspaces/${slug}/ticket-types/`, { order })).data,
    onSuccess: (rows) => {
      client.setQueryData(["ticket-types", slug], rows);
      toastSuccess("ترتیب نوع‌های تیکت ذخیره شد.");
    },
    onError: (error) => toastError(error, "ذخیرهٔ ترتیب نوع‌های تیکت انجام نشد"),
  });
}

export function useSetTypeTarget() {
  const slug = useSlug() ?? "";
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: { typeId: string; minutes: number | null; reason: string }) =>
      (
        await api.post(`/api/workspaces/${slug}/ticket-types/${body.typeId}/target/`, {
          minutes: body.minutes,
          reason: body.reason,
        })
      ).data,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["ticket-types", slug] });
      toastSuccess("مدت هدف پیش‌فرض نوع ذخیره شد");
    },
    onError: (error) => toastError(error, "ذخیرهٔ مدت هدف نوع انجام نشد"),
  });
}
