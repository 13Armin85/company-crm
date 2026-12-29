import { useTicketActionCenter } from "../api/ticket-actions";
/** Ticket core panel (ticket 5): target-time card, overdue banner, extension / delay / contact dialogs,
 * referral card and the unified history. Every action is re-checked by the server. */
import { useEffect, useId, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { DurationInput } from "./duration-input";
import { durationParts, durationLabel, durationError } from "./duration";
import { TicketCountdown } from "./countdown";
import type { FormEvent, ReactNode } from "react";
import { DialogTitle } from "@headlessui/react";
import { ModalCore, PersianDateTimePicker, SearchableSelect } from "@plane/ui";
import {
  AlertTriangle,
  ArrowLeft,
  CalendarClock,
  CheckCircle2,
  CircleDot,
  Clock,
  Minus,
  PauseCircle,
  PenLine,
  Phone,
  RefreshCw,
  Share2,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import {
  useContactResolve,
  useDecideTicketExtension,
  useDelayReport,
  useExtensionPreview,
  useReferTicket,
  useRequestExtension,
  useRespondReferral,
  useSetTicketParent,
  useSetTicketTarget,
  useTicketCard,
  useTicketHistory,
} from "../api/ticket";
import type { TicketCard, TicketDeadline } from "../api/ticket";
import { useMembers } from "../api/workspace";
import { errorMessage } from "../api";
import { plainText, persianDate } from "../utils";
import { stateNameFa } from "../issue-status";
import { Button, Skeleton } from "../components";
import { RelatedRecords } from "../engine/related-records";
import { TicketHeader, TicketTabs } from "./ticket-header";
import { WorkCompletionDialog } from "./work-completion";
import type { RecordedWork, WorkPeriod } from "../api/ticket";
import { PortalTab } from "./portal-tab";
import type { HeaderAction, TicketMenuAction, TicketTab } from "./ticket-header";
import { api, useSlug } from "../api/client";
import { Link } from "react-router";
import { formatWorkingMinutes } from "../workflow/model";
import {
  DEADLINE_STATES,
  isTicketTimelineEvent,
  HISTORY_KINDS,
  eventTitle,
  contactErrors,
  deadlineSummary,
  delayErrors,
  extensionErrors,
  faDigits,
  historyValue,
  ticketEndAt,
  persianMoment,
  progressPercent,
} from "./model";

const ZONE = "Asia/Tehran";
const ICONS = { clock: Clock, alert: AlertTriangle, check: CheckCircle2, pause: PauseCircle, dash: Minus };

function Errors({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <ul className="ticket-errors" role="alert">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

function Dialog({
  title,
  kicker,
  onClose,
  onSubmit,
  children,
  pending,
  submitLabel,
  bare,
}: {
  bare?: boolean;
  title: string;
  kicker: string;
  onClose: () => void;
  onSubmit: (event: FormEvent) => void;
  children: ReactNode;
  pending?: boolean;
  submitLabel: string;
}) {
  const form = (
    <form className="ticket-dialog" onSubmit={onSubmit} noValidate>
      <header>
        <span className="modal-kicker">{kicker}</span>
        {bare ? <h2>{title}</h2> : <DialogTitle as="h2">{title}</DialogTitle>}
      </header>
      {children}
      <footer>
        <Button variant="secondary" disabled={pending} onClick={onClose}>
          انصراف
        </Button>
        <Button type="submit" disabled={pending}>
          {submitLabel}
        </Button>
      </footer>
    </form>
  );
  if (bare) return form;
  return (
    <ModalCore
      isOpen
      className="create-modal ticket-modal"
      dialogClassName="ticket-dialog-layer"
      handleClose={() => !pending && onClose()}
    >
      {form}
    </ModalCore>
  );
}

/** A disabled action keeps its place and says why (section 6.1). */
function ActionButton({
  label,
  why,
  enabled,
  onClick,
  variant = "secondary",
}: {
  label: string;
  why?: string;
  enabled: boolean;
  onClick: () => void;
  variant?: "primary" | "secondary" | "danger";
}) {
  const id = useMemo(() => `why-${Math.random().toString(36).slice(2)}`, []);
  return (
    <span className="ticket-action">
      <button
        type="button"
        className={`button button-${variant}`}
        disabled={!enabled}
        aria-describedby={!enabled && why ? id : undefined}
        onClick={onClick}
      >
        {label}
      </button>
      {!enabled && why && (
        <small id={id} className="ticket-why">
          {why}
        </small>
      )}
    </span>
  );
}

// ---------------------------------------------------------------- target card

export function TargetCard({
  deadline,
  readOnly,
  inline = false,
  onSetTarget,
  onExtension,
  onDecide,
  onReport,
}: {
  deadline: TicketDeadline;
  readOnly?: boolean;
  inline?: boolean;
  onSetTarget: () => void;
  onExtension: () => void;
  onDecide: (approve: boolean) => void;
  onReport?: () => void;
}) {
  const presentation = DEADLINE_STATES[deadline.state];
  const headingId = useId();
  const Icon = ICONS[presentation.icon];
  const percent = progressPercent(deadline);
  const pending = deadline.pending_extension;
  const end = ticketEndAt(deadline);
  const budget = deadline.target_minutes ?? (deadline.duration_days ? deadline.duration_days * 1440 : null);
  const running = Boolean(deadline.started_at);
  const showClock = running && (deadline.state !== "closed" || Boolean(deadline.stopped_at));
  const showBadge = !inline || deadline.state === "near_due" || deadline.state === "overdue";
  return (
    <section
      className={`ticket-card ticket-target ticket-tone-${presentation.tone}${inline ? " ticket-target-inline" : ""}`}
      aria-labelledby={headingId}
    >
      <header className="ticket-target-heading">
        <h3 id={headingId}>
          <CalendarClock size={17} aria-hidden />
          مهلت انجام
        </h3>
        {showBadge && (
          <span className={`ticket-pill ticket-pill-${presentation.tone}`}>
            <Icon size={13} aria-hidden />
            {presentation.label}
          </span>
        )}
      </header>
      <div className="ticket-target-overview">
        {(!inline || budget !== null || !showClock) && (
          <div className="ticket-target-budget">
            {(!inline || budget !== null) && <span>مهلت کل</span>}
            <strong>{durationLabel(budget, deadline.clock_mode === "working")}</strong>
          </div>
        )}
        {(!inline || showClock || (budget !== null && deadline.state !== "closed")) && (
          <div className="ticket-target-clock">
            {(!inline || showClock) && (
              <span>
                {deadline.state === "closed"
                  ? "زمان ثبت‌شده"
                  : deadline.state === "overdue"
                    ? "تأخیر از مهلت"
                    : deadline.target_at
                      ? "زمان باقی‌مانده"
                      : "زمان سپری‌شده"}
              </span>
            )}
            {running ? (
              <TicketCountdown
                clock={deadline.clock}
                target={deadline.target_at}
                started={deadline.clock_started_at ?? deadline.started_at}
                stopped={deadline.stopped_at}
                active={
                  ["running", "near_due", "overdue"].includes(deadline.state) ||
                  (deadline.state === "none" && !deadline.stopped_at)
                }
                paused={deadline.state === "paused"}
              />
            ) : (
              <strong className="ticket-target-awaiting">هنوز شروع نشده</strong>
            )}
          </div>
        )}
      </div>
      {percent !== null && (
        <div className="ticket-target-progress">
          {!inline && (
            <div>
              <span>مصرف مهلت</span>
              <span>{faDigits(Math.round(percent))}٪</span>
            </div>
          )}
          <div
            className="ticket-track-bar"
            role="progressbar"
            aria-label="مصرف مهلت"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            aria-valuetext={deadlineSummary(deadline)}
          >
            <span className="ticket-track-fill" style={{ inlineSize: `${percent}%` }} />
          </div>
        </div>
      )}
      {running || end ? (
        <dl className="ticket-target-dates">
          {(!inline || deadline.started_at) && (
            <div>
              <dt>شروع انجام</dt>
              <dd>
                {deadline.started_at ? (
                  <time dateTime={deadline.started_at}>
                    {persianDate(deadline.started_at, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
                  </time>
                ) : (
                  "—"
                )}
              </dd>
            </div>
          )}
          {(!inline || end) && (
            <div>
              <dt>تاریخ پایان تیکت</dt>
              <dd>
                {end ? (
                  <time dateTime={end}>
                    {persianDate(end, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
                  </time>
                ) : (
                  "—"
                )}
              </dd>
            </div>
          )}
        </dl>
      ) : null}
      {deadline.state === "overdue" && deadline.last_delay_report && (
        <blockquote className="ticket-quote">
          <small>آخرین گزارش تأخیر</small>
          {deadline.last_delay_report.reason} — برآورد پایان {deadline.last_delay_report.expected_text}
        </blockquote>
      )}
      {pending && (
        <div className="ticket-pending" role="status">
          <strong>تمدید در انتظار تأیید {pending.approver}</strong>
          <span>
            {!inline && `موعد فعلی همچنان ${pending.previous_target_text} است. `}
            موعد پیشنهادی {pending.requested_target_text}.
          </span>
          <span className="ticket-muted">دلیل: {pending.reason}</span>
          {deadline.can.decide_extension && (
            <div className="ticket-actions">
              <Button onClick={() => onDecide(true)}>تأیید تمدید</Button>
              <Button variant="danger" onClick={() => onDecide(false)}>
                رد تمدید
              </Button>
            </div>
          )}
        </div>
      )}
      {(deadline.can.set_target ||
        (!readOnly && (deadline.can.request_extension || (onReport && deadline.can.report_delay)))) && (
        <div className="ticket-actions ticket-card-footer">
          {deadline.can.set_target && <ActionButton label="تنظیم مهلت" enabled onClick={onSetTarget} />}
          {!readOnly && deadline.can.request_extension && (
            <ActionButton label="درخواست تمدید" enabled onClick={onExtension} />
          )}
          {!readOnly && onReport && deadline.can.report_delay && (
            <Button variant="danger" onClick={onReport}>
              ثبت گزارش تأخیر
            </Button>
          )}
        </div>
      )}
    </section>
  );
}

export function OverdueBanner({ deadline, onReport }: { deadline: TicketDeadline; onReport: () => void }) {
  if (deadline.state !== "overdue") return null;
  return (
    <div className="ticket-banner" role="alert">
      <span className="ticket-banner-icon" aria-hidden>
        <AlertTriangle size={18} />
      </span>
      <span className="ticket-banner-text">
        <strong>
          {deadline.due_date
            ? `مهلت انجام در ${persianDate(deadline.due_date)} گذشته است`
            : `${formatWorkingMinutes(deadline.overdue_minutes)} از موعد گذشته`}
        </strong>
        <small>
          {deadline.delay_report_needed
            ? "دلیل تأخیر، وضعیت پیشرفت و زمان پایان جدید را ثبت کنید."
            : "گزارش تأخیر برای این موعد ثبت شده است."}
        </small>
      </span>
      {deadline.can.report_delay && (
        <Button variant="danger" onClick={onReport}>
          ثبت گزارش تأخیر
        </Button>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- dialogs

export function TargetDialog({
  id,
  deadline,
  onClose,
  bare,
}: {
  id: string;
  deadline: TicketDeadline;
  onClose: () => void;
  bare?: boolean;
}) {
  const initial =
    deadline.duration_spec ??
    (deadline.clock_mode === "working" ? { days: 0, hours: 0 } : durationParts(deadline.target_minutes));
  const [days, setDays] = useState(String(initial.days));
  const [hours, setHours] = useState(String(initial.hours));
  const [reason, setReason] = useState("");
  const [clearing, setClearing] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const mutation = useSetTicketTarget(id);
  const invalidDuration = clearing ? undefined : durationError(days, hours);
  const errors = [...(invalidDuration ? [invalidDuration] : []), ...(!reason.trim() ? ["دلیل تغییر را بنویسید."] : [])];
  return (
    <Dialog
      bare={bare}
      title="مهلت انجام"
      kicker="زمان‌بندی تیکت"
      pending={mutation.isPending}
      submitLabel="ذخیره"
      onClose={onClose}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(true);
        if (errors.length) return;
        mutation.mutate(
          {
            start_date: null,
            due_date: null,
            duration: { days: clearing ? 0 : Number(days), hours: clearing ? 0 : Number(hours) },
            reason,
          },
          { onSuccess: onClose }
        );
      }}
    >
      {!clearing && <DurationInput days={days} hours={hours} onDays={setDays} onHours={setHours} />}
      {(deadline.due_date || deadline.target_minutes) && (
        <label className="ticket-check">
          <input type="checkbox" checked={clearing} onChange={(event) => setClearing(event.target.checked)} /> حذف مهلت
          انجام
        </label>
      )}
      <label>
        <span>دلیل تغییر</span>
        <textarea value={reason} onChange={(event) => setReason(event.target.value)} required />
      </label>
      <Errors items={submitted ? errors : []} />
      {mutation.error && <Errors items={[errorMessage(mutation.error, "ذخیره انجام نشد.")]} />}
    </Dialog>
  );
}

export function ExtensionDialog({ id, onClose, bare }: { id: string; onClose: () => void; bare?: boolean }) {
  const [hours, setHours] = useState("1");
  const [days, setDays] = useState("0");
  const admins = useTicketActionCenter();
  const [reason, setReason] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const total = Number(days) * 1440 + Number(hours) * 60;
  const [debounced, setDebounced] = useState(total);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(total), 350);
    return () => window.clearTimeout(timer);
  }, [total]);
  const preview = useExtensionPreview(id, debounced, Boolean(admins.data?.admins.length), undefined, {
    days: Number(days),
    hours: Number(hours),
  });
  const mutation = useRequestExtension(id);
  const errors = [
    ...extensionErrors(total, reason),
    ...(durationError(days, hours) ? [durationError(days, hours)!] : []),
    ...(!admins.data?.admins.length
      ? ["ادمین باید بررسی‌کنندگان درخواست افزایش مهلت را در تنظیمات دسترسی مشخص کند."]
      : []),
  ];
  return (
    <Dialog
      bare={bare}
      title="درخواست تمدید موعد"
      kicker="تمدید"
      pending={mutation.isPending}
      submitLabel="ارسال درخواست"
      onClose={onClose}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(true);
        if (errors.length || !total) return;
        mutation.mutate({ duration: { days: Number(days), hours: Number(hours) }, reason }, { onSuccess: onClose });
      }}
    >
      <DurationInput legend="مدت تمدید" days={days} hours={hours} onDays={setDays} onHours={setHours} />
      <label>
        <span>دلیل (اجباری)</span>
        <textarea value={reason} onChange={(event) => setReason(event.target.value)} required />
      </label>
      <fieldset className="extension-recipients">
        <legend>بررسی‌کنندگان تعیین‌شده در تنظیمات دسترسی</legend>
        <p>درخواست برای افراد دارای مجوز بررسی افزایش مهلت ارسال می‌شود. ادمین این افراد را تعیین می‌کند.</p>
        {admins.isLoading && <p role="status">در حال دریافت بررسی‌کنندگان…</p>}
        {admins.isError && (
          <p role="alert">
            فهرست بررسی‌کنندگان دریافت نشد.{" "}
            <button type="button" onClick={() => void admins.refetch()}>
              تلاش دوباره
            </button>
          </p>
        )}
        {admins.data?.admins.map((admin) => (
          <p key={admin.id}>{admin.title}</p>
        ))}
        {admins.data && !admins.data.admins.length && <p>بررسی‌کننده‌ای در تنظیمات دسترسی تعیین نشده است.</p>}
      </fieldset>
      <div className="ticket-preview" aria-live="polite">
        {preview.isFetching ? (
          <span>در حال محاسبه از تقویم کاری…</span>
        ) : preview.error ? (
          <span className="ticket-error-text">{errorMessage(preview.error, "پیش‌نمایش محاسبه نشد.")}</span>
        ) : preview.data ? (
          <>
            <span>موعد فعلی: {preview.data.current_target_text}</span>
            <strong>پایان جدید در صورت تأیید: {preview.data.requested_target_text}</strong>
            <span>
              گیرندگان: {preview.data.recipients?.map((person) => person.name).join("، ") || preview.data.approver.name}
            </span>
          </>
        ) : (
          <span>مدت اضافه را وارد کنید تا پایان جدید محاسبه شود.</span>
        )}
      </div>
      <p className="ticket-hint">
        تا تأیید بررسی‌کنندهٔ مجاز، موعد فعلی تغییر نمی‌کند. این تمدید اضافه‌کاری یا ساعت حضور نیست.
      </p>
      <Errors items={submitted ? errors : []} />
      {mutation.error && <Errors items={[errorMessage(mutation.error, "ثبت درخواست انجام نشد.")]} />}
    </Dialog>
  );
}

export function DecideDialog({
  id,
  card,
  approve,
  onClose,
}: {
  id: string;
  card: TicketCard;
  approve: boolean;
  onClose: () => void;
}) {
  const pending = card.deadline.pending_extension;
  const [reason, setReason] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const mutation = useDecideTicketExtension(id);
  const errors = !approve && !reason.trim() ? ["دلیل رد درخواست الزامی است."] : [];
  if (!pending) return null;
  const previous = card.deadline.extensions.filter((row) => row.id !== pending.id);
  return (
    <Dialog
      title={approve ? "تأیید تمدید" : "رد تمدید"}
      kicker="تصمیم تمدید"
      pending={mutation.isPending}
      submitLabel={approve ? "تأیید" : "رد"}
      onClose={onClose}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(true);
        if (errors.length) return;
        mutation.mutate({ extensionId: pending.id, approve, reason }, { onSuccess: onClose });
      }}
    >
      <dl className="ticket-facts">
        <div>
          <dt>موعد فعلی</dt>
          <dd>{pending.previous_target_text}</dd>
        </div>
        <div>
          <dt>موعد پیشنهادی</dt>
          <dd>{pending.requested_target_text}</dd>
        </div>
        <div>
          <dt>دلیل</dt>
          <dd>{pending.reason}</dd>
        </div>
      </dl>
      {previous.length > 0 && (
        <details>
          <summary>تمدیدهای قبلی ({faDigits(previous.length)})</summary>
          <ul className="ticket-list">
            {previous.map((row) => (
              <li key={row.id}>
                {row.status_title} — {row.previous_target_text} ← {row.requested_target_text}
              </li>
            ))}
          </ul>
        </details>
      )}
      <label>
        <span>{approve ? "توضیح (اختیاری)" : "دلیل رد (اجباری)"}</span>
        <textarea value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>
      <Errors items={submitted ? errors : []} />
      {mutation.error && <Errors items={[errorMessage(mutation.error, "ثبت تصمیم انجام نشد.")]} />}
    </Dialog>
  );
}

export function DelayDialog({ id, onClose, bare }: { id: string; onClose: () => void; bare?: boolean }) {
  const [reason, setReason] = useState("");
  const [progress, setProgress] = useState("");
  const [expected, setExpected] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const mutation = useDelayReport(id);
  const errors = delayErrors(reason, progress, expected);
  return (
    <Dialog
      bare={bare}
      title="گزارش تأخیر"
      kicker="دیرکرد"
      pending={mutation.isPending}
      submitLabel="ثبت گزارش"
      onClose={onClose}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(true);
        if (errors.length || !expected) return;
        mutation.mutate({ reason, progress, expected_at: expected }, { onSuccess: onClose });
      }}
    >
      <label>
        <span>دلیل تأخیر</span>
        <textarea value={reason} onChange={(event) => setReason(event.target.value)} required />
      </label>
      <label>
        <span>وضعیت پیشرفت</span>
        <textarea value={progress} onChange={(event) => setProgress(event.target.value)} required />
      </label>
      <PersianDateTimePicker
        label="زمان پایان جدید"
        value={expected ?? undefined}
        timeZone={ZONE}
        onChange={(value: string) => setExpected(value || null)}
      />
      <p className="ticket-hint">این برآورد موعد رسمی را تغییر نمی‌دهد؛ برای تغییر موعد درخواست تمدید بدهید.</p>
      <Errors items={submitted ? errors : []} />
      {mutation.error && <Errors items={[errorMessage(mutation.error, "ثبت گزارش انجام نشد.")]} />}
    </Dialog>
  );
}

export function ContactDialog({
  id,
  card,
  onClose,
  bare,
}: {
  id: string;
  card: TicketCard;
  onClose: () => void;
  bare?: boolean;
}) {
  const [channel, setChannel] = useState(card.contact_channels[0]?.code ?? "");
  const [contactName, setContactName] = useState("");
  const [contactAt, setContactAt] = useState<string | null>(null);
  const [summary, setSummary] = useState("");
  const [resolved, setResolved] = useState<boolean | null>(null);
  const [notifyCustomer, setNotifyCustomer] = useState(false);
  const [customerId, setCustomerId] = useState(card.details.customers?.[0]?.id ?? "");
  const [activityKind, setActivityKind] = useState<"support" | "phone">(
    card.details.type === "تماس تلفنی" ? "phone" : "support"
  );
  const [activityStart, setActivityStart] = useState("");
  const [activityEnd, setActivityEnd] = useState("");
  const [confirmActivity, setConfirmActivity] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const mutation = useContactResolve(id);
  const needsActivity =
    resolved === true &&
    ["پشتیبانی نرم افزار", "حل پشتیبانی", "با پشتیبانی حل شد", "تماس تلفنی"].includes(card.details.type ?? "");
  const startMs = Date.parse(activityStart);
  const endMs = Date.parse(activityEnd);
  const errors = [
    ...contactErrors({ channel, contactName, summary, resolved }),
    ...(needsActivity && !customerId ? ["مشتری مرتبط با تیکت را انتخاب کنید."] : []),
    ...(needsActivity &&
    (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs || endMs > Date.now())
      ? ["بازهٔ واقعی فعالیت را با شروع پیش از پایان و در گذشته وارد کنید."]
      : []),
    ...(needsActivity && !confirmActivity ? ["ثبت زمان واقعی فعالیت را صریحاً تأیید کنید."] : []),
  ];
  return (
    <Dialog
      bare={bare}
      title="حل در تماس اول"
      kicker="مسیر کوتاه"
      pending={mutation.isPending}
      submitLabel="ثبت تماس"
      onClose={onClose}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(true);
        if (errors.length || resolved === null) return;
        mutation.mutate(
          {
            channel,
            contact_name: contactName,
            summary,
            resolved,
            ...(contactAt ? { contact_at: contactAt } : {}),
            ...(card.portal ? { notify_customer: notifyCustomer } : {}),
            ...(needsActivity
              ? {
                  customer_id: customerId,
                  activity_kind: activityKind,
                  starts_at: new Date(startMs).toISOString(),
                  ends_at: new Date(endMs).toISOString(),
                  confirm_activity: confirmActivity,
                }
              : {}),
          },
          { onSuccess: onClose }
        );
      }}
    >
      <div className="ticket-chips" role="radiogroup" aria-label="کانال تماس">
        {card.contact_channels.map((item) => (
          <button
            key={item.code}
            type="button"
            role="radio"
            aria-checked={channel === item.code}
            className={`ticket-chip ${channel === item.code ? "is-active" : ""}`}
            onClick={() => setChannel(item.code)}
          >
            {item.title}
          </button>
        ))}
      </div>
      <label>
        <span>مخاطب</span>
        <input value={contactName} onChange={(event) => setContactName(event.target.value)} required />
      </label>
      <PersianDateTimePicker
        label="زمان تماس (پیش‌فرض: اکنون)"
        value={contactAt ?? undefined}
        timeZone={ZONE}
        onChange={(value: string) => setContactAt(value || null)}
      />
      <label>
        <span>خلاصهٔ گفتگو</span>
        <textarea value={summary} onChange={(event) => setSummary(event.target.value)} required />
      </label>
      <div className="ticket-outcomes" role="radiogroup" aria-label="نتیجهٔ تماس">
        <button
          type="button"
          role="radio"
          aria-checked={resolved === true}
          className={`ticket-outcome ${resolved === true ? "is-active" : ""}`}
          onClick={() => setResolved(true)}
        >
          <CheckCircle2 size={18} aria-hidden /> حل شد — تیکت بسته شود
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={resolved === false}
          className={`ticket-outcome ${resolved === false ? "is-active" : ""}`}
          onClick={() => setResolved(false)}
        >
          <RefreshCw size={18} aria-hidden /> حل نشد — ادامه در مسیر عادی
        </button>
      </div>
      {needsActivity && (
        <div className="ticket-contact-activity">
          <label>
            <span>مشتری</span>
            <select value={customerId} onChange={(event) => setCustomerId(event.target.value)}>
              <option value="">انتخاب مشتری</option>
              {card.details.customers?.map((customer) => (
                <option key={customer.id} value={customer.id}>
                  {customer.title}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>نوع فعالیت</span>
            <select
              value={activityKind}
              onChange={(event) => setActivityKind(event.target.value as "support" | "phone")}
            >
              <option value="support">پشتیبانی/رسیدگی</option>
              <option value="phone">تماس تلفنی</option>
            </select>
          </label>
          <label>
            <span>شروع فعالیت</span>
            <input
              type="datetime-local"
              value={activityStart}
              onChange={(event) => setActivityStart(event.target.value)}
            />
          </label>
          <label>
            <span>پایان فعالیت</span>
            <input type="datetime-local" value={activityEnd} onChange={(event) => setActivityEnd(event.target.value)} />
          </label>
          <label className="ticket-check">
            <input
              type="checkbox"
              checked={confirmActivity}
              onChange={(event) => setConfirmActivity(event.target.checked)}
            />
            <span>زمان واقعی این فعالیت را بررسی و تأیید می‌کنم.</span>
          </label>
        </div>
      )}
      {card.portal && (
        <label className="ticket-check">
          <input
            type="checkbox"
            checked={notifyCustomer}
            onChange={(event) => setNotifyCustomer(event.target.checked)}
          />
          <span>اطلاع به مشتری — خلاصهٔ تماس در درگاه مشتری نمایش داده شود (در غیر این صورت فقط داخلی می‌ماند)</span>
        </label>
      )}
      <Errors items={submitted ? errors : []} />
      {mutation.error && <Errors items={[errorMessage(mutation.error, "ثبت تماس انجام نشد.")]} />}
    </Dialog>
  );
}

function MemberSelect({
  value,
  onChange,
  exclude = [],
  allowed,
}: {
  value: string;
  onChange: (id: string) => void;
  exclude?: string[];
  allowed?: string[];
}) {
  const members = useMembers();
  return (
    <SearchableSelect
      showLabel
      label="گیرنده"
      value={value}
      onChange={onChange}
      options={(members.data ?? [])
        .filter((member) => !exclude.includes(member.id) && (!allowed || allowed.includes(member.id)))
        .map((member) => ({ id: member.id, title: member.displayName, description: member.email }))}
    />
  );
}

export function ReferDialog({
  id,
  mode,
  card,
  withDeadline = false,
  onClose,
}: {
  id: string;
  mode: "refer" | "forward" | "reject";
  card: TicketCard;
  withDeadline?: boolean;
  onClose: () => void;
}) {
  const [userId, setUserId] = useState("");
  const initialDuration =
    card.deadline.duration_spec ??
    (card.deadline.clock_mode === "working" ? { days: 0, hours: 0 } : durationParts(card.deadline.target_minutes || 0));
  const [days, setDays] = useState(String(initialDuration.days));
  const [hours, setHours] = useState(String(initialDuration.hours));
  const [reason, setReason] = useState("");
  const routes = card.status?.referral_routes || [];
  const [workflowTransition, setWorkflowTransition] = useState(routes.length === 1 ? routes[0].code : "");
  const selectedRoute = routes.find((route) => route.code === workflowTransition);
  const [statusValue, setStatusValue] = useState(card.status?.current ?? "");
  const [statusTouched, setStatusTouched] = useState(false);
  const [baselineRevision, setBaselineRevision] = useState(card.revision);
  const serverChanged = baselineRevision !== card.revision;
  const [submitted, setSubmitted] = useState(false);
  const refer = useReferTicket(id);
  const respond = useRespondReferral(id);
  const mutation = mode === "refer" ? refer : respond;
  const errors = [
    ...(mode !== "reject" &&
    card.production_targets?.includes(userId) &&
    !card.deadline.target_minutes &&
    !card.due_date &&
    !withDeadline
      ? ["برای افراد بخش تولید حتماً مهلت انجام تعیین کنید؛ ابتدا آن را از باکس مهلت انجام ثبت کنید."]
      : []),
    ...(mode !== "reject" && !userId ? ["گیرنده را انتخاب کنید."] : []),
    ...(withDeadline && durationError(days, hours) ? [durationError(days, hours)!] : []),
    ...(mode === "reject" && !reason.trim() ? ["دلیل رد ارجاع الزامی است."] : []),
    ...(mode !== "reject" && selectedRoute?.reason_required && !reason.trim()
      ? ["برای این مسیر گردش‌کار، توضیح ارجاع الزامی است."]
      : []),
    ...(mode !== "reject" && routes.length > 1 && !selectedRoute ? ["مسیر گردش‌کار را انتخاب کنید."] : []),
  ];
  const titles = { refer: "ارجاع تیکت", forward: "ارجاع به فرد دیگر", reject: "رد ارجاع" };
  return (
    <Dialog
      title={withDeadline ? "انتخاب مهلت و ارجاع" : titles[mode]}
      kicker="ارجاع"
      pending={mutation.isPending}
      submitLabel={mode === "reject" ? "رد و بازگرداندن" : "ارجاع"}
      onClose={onClose}
      onSubmit={(event) => {
        event.preventDefault();
        setSubmitted(true);
        if (errors.length || serverChanged) return;
        const status =
          statusTouched &&
          !card.status?.workflow_managed &&
          statusValue !== card.status?.current &&
          card.status?.can_change
            ? statusValue
            : undefined;
        if (mode === "refer")
          refer.mutate(
            {
              user_id: userId,
              revision: baselineRevision,
              reason,
              ...(workflowTransition ? { workflow_transition: workflowTransition } : {}),
              status,
              ...(withDeadline
                ? { set_deadline: true, target_duration: { days: Number(days), hours: Number(hours) } }
                : {}),
            },
            { onSuccess: onClose }
          );
        else
          respond.mutate(
            {
              action: mode,
              revision: baselineRevision,
              reason,
              ...(mode === "forward"
                ? {
                    user_id: userId,
                    status,
                    ...(workflowTransition ? { workflow_transition: workflowTransition } : {}),
                  }
                : {}),
            },
            { onSuccess: onClose }
          );
      }}
    >
      {serverChanged && (
        <div role="alert" className="ticket-errors">
          <p>اطلاعات تیکت تغییر کرده است. وضعیت تازه را بررسی کنید؛ گیرنده و توضیح شما حفظ شده‌اند.</p>
          <p>
            وضعیت فعلی:{" "}
            {stateNameFa(card.status?.options.find((option) => option.id === card.status?.current)?.title || "")}
          </p>
          <Button
            type="button"
            onClick={() => {
              setStatusValue(card.status?.current ?? "");
              setStatusTouched(false);
              setBaselineRevision(card.revision);
              mutation.reset();
            }}
          >
            تأیید نسخهٔ جدید و ادامه
          </Button>
        </div>
      )}
      {mode !== "reject" && <MemberSelect value={userId} onChange={setUserId} allowed={card.referral_targets} />}
      {withDeadline && (
        <DurationInput legend="مهلت انجام" days={days} hours={hours} onDays={setDays} onHours={setHours} />
      )}
      {withDeadline && card.deadline.target_text && (
        <p className="ticket-muted">مهلت فعلی: {card.deadline.target_text}</p>
      )}
      {mode === "reject" && card.active_referral && (
        <p className="ticket-muted">تیکت به ارجاع‌دهنده ({card.active_referral.by}) برمی‌گردد.</p>
      )}
      {mode !== "reject" && (
        <>
          {routes.length > 1 && (
            <SearchableSelect
              label="مسیر گردش‌کار"
              value={workflowTransition}
              onChange={setWorkflowTransition}
              options={routes.map((route) => ({ id: route.code, title: route.title }))}
            />
          )}
          {card.status?.workflow_managed && (
            <p className="ticket-muted">
              وضعیت پس از ارجاع:{" "}
              {selectedRoute?.status_title ||
                stateNameFa(card.status.options.find((option) => option.id === card.status?.current)?.title || "")}
            </p>
          )}
          {card.status && !card.status.workflow_managed && (
            <label>
              <span>وضعیت</span>
              <select
                value={statusTouched ? statusValue : (card.status.current ?? "")}
                disabled={!card.status.can_change}
                onChange={(event) => {
                  setStatusTouched(true);
                  setStatusValue(event.target.value);
                }}
              >
                {card.status.options.map((option) => (
                  <option key={option.id} value={option.id}>
                    {stateNameFa(option.title)}
                  </option>
                ))}
              </select>
              {!card.status.can_change && <small className="ticket-why">{card.status.why}</small>}
            </label>
          )}
        </>
      )}
      <label>
        <span>
          {mode === "reject"
            ? "دلیل رد (اجباری)"
            : selectedRoute?.reason_required
              ? "توضیح ارجاع (الزامی)"
              : "توضیح ارجاع (اختیاری)"}
        </span>
        <textarea
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          required={mode === "reject" || selectedRoute?.reason_required}
        />
      </label>
      <Errors items={submitted ? errors : []} />
      {mutation.error && <Errors items={[errorMessage(mutation.error, "ارجاع انجام نشد.")]} />}
    </Dialog>
  );
}

export function ReferralCard({
  card,
  onRefer,
  onRespond,
  accepting,
  onAccept,
}: {
  card: TicketCard;
  onRefer: () => void;
  onRespond: (mode: "forward" | "reject") => void;
  accepting?: boolean;
  onAccept: () => void;
}) {
  const active = card.active_referral;
  const chain = card.referrals.filter((row) => row.outcome === "referred").slice(-3);
  return (
    <section className="ticket-card" aria-labelledby="ticket-referral-title">
      <header>
        <h3 id="ticket-referral-title">ارجاع</h3>
        <Share2 size={16} aria-hidden className="ticket-card-glyph" />
      </header>
      {active ? (
        <div className="ticket-pending" role="status">
          <div className="ticket-handoff" aria-label={`ارجاع از ${active.by} به ${active.to}`}>
            <span className="ticket-person">{active.by}</span>
            <ArrowLeft size={16} aria-hidden />
            <span className="ticket-person is-current">{active.to}</span>
          </div>
          <span>دلیل: {active.reason}</span>
          {active.mine ? (
            <div className="ticket-actions">
              <Button disabled={accepting} onClick={onAccept}>
                پذیرش
              </Button>
              <Button variant="danger" onClick={() => onRespond("reject")}>
                رد با دلیل
              </Button>
              <Button variant="secondary" onClick={() => onRespond("forward")}>
                ارجاع به فرد دیگر
              </Button>
            </div>
          ) : (
            <span className="ticket-muted">در انتظار پاسخ {active.to}</span>
          )}
        </div>
      ) : (
        <p className="ticket-muted">ارجاع در انتظار پاسخی وجود ندارد.</p>
      )}
      {!active && chain.length > 0 && (
        <ol className="ticket-chain" aria-label="آخرین ارجاع‌ها">
          {chain.map((row) => (
            <li key={row.id}>
              <span>
                {row.by} ← {row.to}
              </span>
              {row.response_title && (
                <span className={`ticket-chip-static is-${row.response}`}>{row.response_title}</span>
              )}
            </li>
          ))}
        </ol>
      )}
      {!card.read_only && (
        <div className="ticket-actions ticket-card-footer">
          <ActionButton
            label="ارجاع"
            enabled={card.can.refer && !active}
            why={active ? "یک ارجاع در انتظار پاسخ است." : "فقط مسئول یا مدیر دارای مجوز ارجاع می‌تواند ارجاع دهد."}
            onClick={onRefer}
          />
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- core fields (ن۱)

export function ParentDialog({
  id,
  card,
  onClose,
  bare,
}: {
  id: string;
  card: TicketCard;
  onClose: () => void;
  bare?: boolean;
}) {
  const slug = useSlug() ?? "";
  const [parentId, setParentId] = useState(card.details.parent?.id ?? "");
  const [options, setOptions] = useState<{ id: string; title: string }[]>([]);
  const mutation = useSetTicketParent(id);
  useEffect(() => {
    if (!slug) return;
    const controller = new AbortController();
    void api
      .post(
        `/api/workspaces/${slug}/engine/entities/ticket/query/`,
        {
          definition: { version: 1, type: "table", columns: [{ field: "title", width: 180 }], sort: [] },
          page_size: 200,
        },
        { signal: controller.signal }
      )
      .then((response) =>
        setOptions(
          (response.data.results as { id: string; title: string; number?: string }[])
            .filter((row) => row.id !== id)
            .map((row) => ({ id: row.id, title: row.number ? `${row.number} · ${row.title}` : row.title }))
        )
      )
      .catch(() => setOptions([]));
    return () => controller.abort();
  }, [slug, id]);
  return (
    <Dialog
      bare={bare}
      title="تیکت والد"
      kicker="والد / فرزند"
      pending={mutation.isPending}
      submitLabel="ذخیره"
      onClose={onClose}
      onSubmit={(event) => {
        event.preventDefault();
        mutation.mutate({ parent_id: parentId || null }, { onSuccess: onClose });
      }}
    >
      <SearchableSelect
        showLabel
        label="تیکت والد"
        value={parentId}
        onChange={setParentId}
        options={[{ id: "", title: "بدون والد" }, ...options]}
      />
      <p className="ticket-hint">والد باید در همین شرکت باشد و نمی‌تواند خود این تیکت یا یکی از زیرتیکت‌هایش باشد.</p>
      {mutation.error && <Errors items={[errorMessage(mutation.error, "ذخیره انجام نشد.")]} />}
    </Dialog>
  );
}

// ---------------------------------------------------------------- history (6.9)

const EVENT_GLYPHS: Record<string, LucideIcon> = {
  status: CircleDot,
  assignee: Share2,
  deadline: Clock,
  extension: CalendarClock,
  delay: AlertTriangle,
  contact: Phone,
  lifecycle: CheckCircle2,
  fields: PenLine,
  work: Clock,
};

function describeWorkPeriod(value: unknown) {
  const row = value as WorkPeriod | null;
  if (!row?.date) return "—";
  return `${persianDate(row.date, { year: "numeric" })}، ${faDigits(row.from)} تا ${faDigits(row.to)}، ${formatWorkingMinutes(row.seconds / 60)}، ${row.performer}${row.note ? `، ${row.note}` : ""}`;
}

export function TicketHistory({ id, inTab = false }: { id: string; inTab?: boolean }) {
  const [kind, setKind] = useState("");
  const history = useTicketHistory(id, kind);
  const visibleEvents =
    history.data?.filter(
      (event) =>
        isTicketTimelineEvent(event) &&
        (event.kind !== "status" ||
          (event.before != null &&
            event.after != null &&
            JSON.stringify(event.before) !== JSON.stringify(event.after) &&
            !(event.before_label && event.after_label && event.before_label === event.after_label)))
    ) || [];
  return (
    <section className="ticket-history" aria-label="رویدادهای تیکت">
      <header>
        {!inTab && <h3>سابقه</h3>}
        <div className="ticket-chips" role="tablist" aria-label="فیلتر نوع رویداد">
          {HISTORY_KINDS.map((item) => (
            <button
              key={item.id || "all"}
              type="button"
              role="tab"
              aria-selected={kind === item.id}
              className={`ticket-chip ${kind === item.id ? "is-active" : ""}`}
              onClick={() => setKind(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </header>
      {history.isLoading ? (
        <Skeleton rows={3} />
      ) : history.error ? (
        <div className="ticket-error-text" role="alert">
          دریافت سابقه انجام نشد.{" "}
          <button type="button" className="button button-ghost" onClick={() => void history.refetch()}>
            تلاش دوباره
          </button>
        </div>
      ) : !visibleEvents.length ? (
        <p className="ticket-muted">رویدادی برای این فیلتر ثبت نشده است.</p>
      ) : (
        <ol className="ticket-timeline">
          {visibleEvents.map((event) => {
            const Glyph = EVENT_GLYPHS[event.kind] ?? PenLine;
            const before =
              event.type === "ticket.referred" ? "—" : event.before_label || historyValue(event.before, event.field);
            const after =
              event.type === "ticket.referred"
                ? String(event.metadata.to_name || "گیرنده")
                : event.after_label || historyValue(event.after, event.field);
            const snapshot = event.metadata.status as TicketCard["status"];
            const referredStatus = snapshot?.options?.find((option) => option.id === snapshot.current)?.title;
            const changed = event.kind === "status" && before !== "—" && after !== "—" && before !== after;
            return (
              <li key={event.id} className={`ticket-event ticket-event-${event.kind}`}>
                <span className="ticket-event-icon" aria-hidden>
                  <Glyph size={14} />
                </span>
                <div className="ticket-event-body">
                  <div className="ticket-event-head">
                    <strong>{eventTitle(event.type, event.field, event.metadata)}</strong>
                    <time dateTime={event.created_at ?? undefined}>
                      {event.created_text || persianMoment(event.created_at)}
                    </time>
                  </div>
                  <small className="ticket-event-actor">
                    {event.type === "record.created"
                      ? `ساخته شده توسط ${event.actor}`
                      : event.type === "ticket.referred"
                        ? `ارجاع توسط ${event.actor} به ${after}`
                        : event.actor}
                  </small>
                  {changed && (
                    <span className="ticket-event-change">
                      وضعیت از <bdi>{before}</bdi> به <bdi>{after}</bdi> تغییر کرد.
                    </span>
                  )}
                  {referredStatus && (
                    <span className="ticket-event-change">وضعیت پس از ارجاع: {stateNameFa(referredStatus)}</span>
                  )}
                  {event.type === "ticket.work_segment" && (
                    <span className="ticket-event-change">
                      {event.before ? `${describeWorkPeriod(event.before)} ← ` : ""}
                      {describeWorkPeriod(event.after)}
                    </span>
                  )}
                  {(event.type === "ticket.work_recorded" || event.type === "ticket.work_corrected") && (
                    <span className="ticket-event-change">
                      مجموع: {formatWorkingMinutes((event.after as RecordedWork).seconds / 60)}
                      {event.type === "ticket.work_recorded" &&
                        `، ${stateNameFa(String((event.before as { status?: string })?.status ?? ""))} ← انجام شده`}
                    </span>
                  )}
                  {event.type === "ticket.work_recorded" &&
                    (event.after as RecordedWork).previous_timer_seconds != null && (
                      <span className="ticket-event-change">
                        مدت تایمر پیش از ثبت:{" "}
                        {formatWorkingMinutes((event.after as RecordedWork).previous_timer_seconds! / 60)} · اختلاف با
                        مدت ثبت‌شده:{" "}
                        {formatWorkingMinutes(
                          Math.abs(
                            (event.after as RecordedWork).seconds -
                              (event.after as RecordedWork).previous_timer_seconds!
                          ) / 60
                        )}
                      </span>
                    )}
                  {event.type === "workflow.field_changed" && (
                    <span className="ticket-event-change">
                      {before} ← {after}
                    </span>
                  )}
                  {event.reason && <span className="ticket-event-reason">دلیل: {plainText(event.reason)}</span>}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- panel

type Open =
  | { kind: "target" }
  | { kind: "extension" }
  | { kind: "decide"; approve: boolean }
  | { kind: "delay" }
  | { kind: "contact" }
  | { kind: "refer"; mode: "refer" | "forward" | "reject"; withDeadline?: boolean }
  | { kind: "parent" }
  | { kind: "completion"; correct: boolean }
  | null;

function ReferralList({ card }: { card: TicketCard }) {
  if (!card.referrals.length) return <p className="ticket-muted">این تیکت هنوز ارجاع نشده است.</p>;
  return (
    <ol className="ticket-timeline">
      {card.referrals.map((row) => (
        <li key={row.id} className="ticket-event ticket-event-assignee">
          <span className="ticket-event-icon" aria-hidden>
            <Share2 size={14} />
          </span>
          <div className="ticket-event-body">
            <div className="ticket-event-head">
              <strong>
                {row.outcome === "referred"
                  ? "ارجاع دستی"
                  : row.outcome === "queued"
                    ? "صف بدون مسئول"
                    : `ارجاع خودکار${row.rule ? ` — «${row.rule}»` : ""}`}
              </strong>
              <time dateTime={row.created_at ?? undefined}>{row.created_text}</time>
            </div>
            <span className="ticket-handoff">
              {row.by && <span className="ticket-person">{row.by}</span>}
              {row.by && row.to && <ArrowLeft size={14} aria-hidden />}
              {row.to && <span className="ticket-person is-current">{row.to}</span>}
              {row.response_title && (
                <span className={`ticket-chip-static is-${row.response}`}>{row.response_title}</span>
              )}
            </span>
            {row.reason && <span className="ticket-event-reason">دلیل: {row.reason}</span>}
            {row.response_reason && <span className="ticket-event-reason">پاسخ: {row.response_reason}</span>}
          </div>
        </li>
      ))}
    </ol>
  );
}

function ChildrenList({ card, onParent }: { card: TicketCard; onParent: () => void }) {
  const d = card.details;
  return (
    <div className="ticket-children-panel">
      <p>
        <span className="ticket-muted">تیکت والد: </span>
        {d.parent ? (
          <Link to={`/entities/ticket/${d.parent.id}`}>{d.parent.name}</Link>
        ) : d.parent_hidden ? (
          "تیکت والد خارج از دسترسی شماست"
        ) : (
          "ندارد"
        )}
      </p>
      {d.children.length ? (
        <ul className="ticket-list">
          {d.children.map((child) => (
            <li key={child.id}>
              <Link to={`/entities/ticket/${child.id}`}>{child.name}</Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="ticket-muted">این تیکت زیرتیکتی ندارد.</p>
      )}
      {!card.read_only && (
        <Button variant="secondary" onClick={onParent}>
          {d.parent ? "تغییر تیکت والد" : "تعیین تیکت والد"}
        </Button>
      )}
    </div>
  );
}

export function TicketCorePanel({
  id,
  page,
}: {
  id: string;
  page?: {
    title: string;
    number: string;
    overview: ReactNode;
    facts: [string, ReactNode][];
    onEdit?: () => void;
    actions: TicketMenuAction[];
    workflow: ReactNode;
    notes: ReactNode;
    inverseRelations: ReactNode;
  };
}) {
  const card = useTicketCard(id);
  const prefix = useId();
  const [open, setOpen] = useState<Open>(null);
  const [params] = useSearchParams();
  const [tab, setTab] = useState<TicketTab>(() => (params.get("tab") === "notes" ? "notes" : "history"));
  const requestedTab = params.get("tab");
  useEffect(() => {
    setTab(requestedTab === "notes" ? "notes" : "history");
  }, [id, requestedTab]);
  if (card.isLoading) return <Skeleton rows={4} />;
  if (card.error || !card.data)
    return (
      <div className="ticket-error-text" role="alert">
        {errorMessage(card.error, "اطلاعات زمان هدف و ارجاع دریافت نشد.")}{" "}
        <button type="button" className="button button-ghost" onClick={() => void card.refetch()}>
          تلاش دوباره
        </button>
      </div>
    );
  const data = card.data;
  const recorded = data.completion?.work;
  const completionActions: TicketMenuAction[] = data.completion
    ? [
        {
          label: "ثبت انجام کار",
          disabled: !data.completion.can_record,
          why: data.completion.why,
          onClick: () => setOpen({ kind: "completion", correct: false }),
        },
        ...(data.completion.can_correct
          ? [
              {
                label: "اصلاح ردیف‌های انجام کار",
                onClick: () => setOpen({ kind: "completion", correct: true }),
              },
            ]
          : []),
      ]
    : [];
  const close = () => setOpen(null);
  const selectAction = (action: HeaderAction) =>
    setOpen(
      action === "refer" || action === "refer_with_deadline"
        ? { kind: "refer", mode: "refer", withDeadline: action === "refer_with_deadline" }
        : { kind: action }
    );
  const header = (
    <TicketHeader
      card={page ? { ...data, title: page.title, number: page.number || data.number } : data}
      page={Boolean(page)}
      onAction={selectAction}
      onEdit={page?.onEdit}
      extraActions={[...completionActions, ...(page?.actions ?? [])]}
      extraFacts={page?.facts}
    />
  );
  const deadline = data.phone_period ? (
    <section className="ticket-card ticket-target ticket-target-inline" aria-label="زمان تماس تلفنی">
      <header className="ticket-target-heading">
        <h3>زمان تماس تلفنی</h3>
      </header>
      <div className="ticket-target-overview">
        <span>
          تاریخ تیکت{" "}
          {data.phone_period.ticket_date
            ? persianDate(data.phone_period.ticket_date, { year: "numeric" })
            : "تاریخ ثبت نشده"}
        </span>
        <span>تاریخ تماس: {data.phone_period.date ? persianDate(data.phone_period.date) : "ثبت نشده"}</span>
        <span>
          از ساعت {data.phone_period.from || "—"} تا ساعت {data.phone_period.to || "—"}
        </span>
      </div>
    </section>
  ) : (
    <TargetCard
      deadline={data.deadline}
      readOnly={data.read_only}
      inline={Boolean(page)}
      onSetTarget={() => setOpen({ kind: "target" })}
      onExtension={() => setOpen({ kind: "extension" })}
      onDecide={(approve) => setOpen({ kind: "decide", approve })}
      onReport={() => setOpen({ kind: "delay" })}
    />
  );
  const activity = (
    <div className="ticket-activity">
      <TicketTabs
        active={tab}
        onChange={setTab}
        prefix={prefix}
        extraTabs={
          page
            ? [
                ["workflow", "گردش کار"],
                ["notes", "یادداشت‌های داخلی"],
              ]
            : undefined
        }
        counts={{
          referrals: data.referrals.length,
          children: data.details.children.length,
        }}
      />
      <div role="tabpanel" id={`${prefix}-tabpanel-${tab}`} aria-labelledby={`${prefix}-tab-${tab}`} tabIndex={0}>
        {tab === "history" && <TicketHistory id={id} inTab />}
        {tab === "portal" && <PortalTab id={id} />}
        {tab === "referrals" && (
          <section className="ticket-history" aria-label="ارجاع‌ها">
            <ReferralList card={data} />
          </section>
        )}
        {tab === "related" && (
          <>
            <RelatedRecords code="ticket" id={id} />
            {page?.inverseRelations}
          </>
        )}
        {tab === "workflow" && page?.workflow}
        {tab === "notes" && page?.notes}
        {tab === "children" && (
          <section className="ticket-history" aria-label="زیرتیکت‌ها">
            <ChildrenList card={data} onParent={() => setOpen({ kind: "parent" })} />
          </section>
        )}
      </div>
    </div>
  );
  return (
    <div className={`ticket-core${page ? " ticket-core-page" : ""}`}>
      {recorded && (
        <section className="ticket-card" aria-label="زمان ثبت انجام کار">
          {recorded.late && <strong>ثبت پس‌از انجام</strong>}
          <p>
            زمان واقعی انجام: {persianMoment(recorded.started_at)} تا {persianMoment(recorded.ended_at)}
          </p>
          <p>مدت کاری خالص: {formatWorkingMinutes(recorded.seconds / 60)}</p>
          <p>
            زمان ساخت تیکت: {persianMoment(recorded.created_at)} · زمان ثبت انجام کار:{" "}
            {persianMoment(recorded.recorded_at)}
          </p>
          {recorded.late_seconds > 0 && <p>دیرکرد: {formatWorkingMinutes(recorded.late_seconds / 60)}</p>}
          {recorded.workflow_message && <p>{recorded.workflow_message}</p>}
        </section>
      )}
      {page ? (
        <>
          <section className="ticket-at-a-glance" aria-label="خلاصه تیکت">
            {header}
            <div className="ticket-overview-body">
              {page.overview}
              {deadline}
            </div>
          </section>
          {activity}
        </>
      ) : (
        <>
          {header}
          <div className="ticket-core-grid">
            <div className="ticket-core-main">{activity}</div>
            <aside className="ticket-core-side">{deadline}</aside>
          </div>
        </>
      )}
      {open?.kind === "target" && <TargetDialog id={id} deadline={data.deadline} onClose={close} />}
      {open?.kind === "extension" && <ExtensionDialog id={id} onClose={close} />}
      {open?.kind === "decide" && <DecideDialog id={id} card={data} approve={open.approve} onClose={close} />}
      {open?.kind === "delay" && <DelayDialog id={id} onClose={close} />}
      {open?.kind === "contact" && <ContactDialog id={id} card={data} onClose={close} />}
      {open?.kind === "refer" && (
        <ReferDialog id={id} card={data} mode={open.mode} withDeadline={open.withDeadline} onClose={close} />
      )}
      {open?.kind === "parent" && <ParentDialog id={id} card={data} onClose={close} />}
      {open?.kind === "completion" && <WorkCompletionDialog id={id} correct={open.correct} onClose={close} />}
    </div>
  );
}
