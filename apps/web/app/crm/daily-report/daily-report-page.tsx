/** «گزارش روزانه»: one page, four sections, quick entry; leave and calendar are shown read-only. */
import { toFa } from "../utils";
import { useEffect, useMemo, useState } from "react";
import { protectReportEdits } from "../bale/updates";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router";
import {
  BellRing,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileBarChart,
  FileText,
  History,
  Sparkles,
  Users,
} from "lucide-react";
import { useWorkspaceAccess } from "../api";
import {
  useDailyMeta,
  useDay,
  useDayHistory,
  useDraft,
  usePrevious,
  useSaveDay,
  useSaveTemplates,
  useTemplates,
  useWorkOptions,
} from "../api/reports";
import type { DayEvent, ReportItem, Suggestion } from "../api/reports";
import { Button, EmptyState, PageHeader, PersianDateInput, Skeleton } from "../components";
import { errorMessage } from "../api/client";
import {
  DayContext,
  FullLeaveNotice,
  HistoryList,
  ItemSection,
  LeaveBanner,
  AbsenceBanner,
  LockNotice,
  Pill,
  SuggestionCard,
} from "./components";
import {
  KINDS,
  dayBadge,
  emptyItem,
  itemErrors,
  itemFromSuggestion,
  itemsFromPrevious,
  itemsOf,
  pendingSuggestions,
  savePayload,
  shiftDate,
} from "./model";

function TemplatesMenu({ onUse, items }: { onUse: (item: ReportItem) => void; items: ReportItem[] }) {
  const templates = useTemplates();
  const save = useSaveTemplates();
  const [open, setOpen] = useState(false);
  const list = (templates.data ?? []).filter((template) => KINDS.some((kind) => kind.code === template.kind));
  return (
    <div className="dr-templates">
      <Button variant="secondary" icon={FileText} onClick={() => setOpen(!open)}>
        قالب شخصی
      </Button>
      {open && (
        <div className="dr-templates-menu" role="menu">
          {list.length === 0 && (
            <p className="dr-muted">قالبی ندارید؛ یک مورد بنویسید و «ذخیره به‌عنوان قالب» را بزنید.</p>
          )}
          {list.map((template) => (
            <div key={template.id} className="dr-template-row">
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  onUse({
                    ...emptyItem(template.kind, template.text),
                    source_kind: "template",
                    source_id: template.id,
                  });
                  setOpen(false);
                }}
              >
                <b>{template.title}</b> <small>{KINDS.find((k) => k.code === template.kind)?.title}</small>
              </button>
              <button
                type="button"
                aria-label="حذف قالب"
                className="dr-link-button"
                onClick={() => save.mutate(list.filter((row) => row.id !== template.id))}
              >
                حذف
              </button>
            </div>
          ))}
          {items.some((item) => item.text.trim()) && (
            <button
              type="button"
              className="dr-link-button"
              disabled={save.isPending}
              onClick={() => {
                const fresh = items
                  .filter((item) => item.text.trim() && !list.some((row) => row.text === item.text.trim()))
                  .slice(0, Math.max(0, 30 - list.length))
                  .map((item) => ({
                    id: crypto.randomUUID(),
                    title: item.text.trim().slice(0, 40),
                    kind: item.kind,
                    text: item.text.trim(),
                  }));
                save.mutate([...list, ...fresh]);
              }}
            >
              ذخیرهٔ موارد فعلی به‌عنوان قالب
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export default function DailyReportPage() {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { data: access, isLoading: accessLoading } = useWorkspaceAccess();
  const meta = useDailyMeta();
  const date = params.get("date") || meta.data?.today || "";
  const user = params.get("user") || undefined;
  const day = useDay(date, user);
  const save = useSaveDay(date);
  const draft = useDraft(date);
  const previous = usePrevious(date);
  const [items, setItems] = useState<ReportItem[]>([]);
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null);
  const [draftScope, setDraftScope] = useState({ date: "", user: "" });
  const [emptyDraft, setEmptyDraft] = useState("");
  const [volunteer, setVolunteer] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [query, setQuery] = useState("");
  const [errors, setErrors] = useState<string[]>([]);
  const history = useDayHistory(date, user, showHistory);
  const options = useWorkOptions(query, Boolean(day.data?.can.edit), date);
  const revision = day.data?.report?.revision ?? 0;
  const localEdits = JSON.stringify(items) !== JSON.stringify(day.data?.report?.items ?? []);
  useEffect(() => {
    protectReportEdits(localEdits);
    return () => protectReportEdits(false);
  }, [localEdits]);

  useEffect(() => {
    setItems(day.data?.report?.items ?? []);
    setErrors([]);
    // Reset local lines when the day, person or saved revision changes (not on every refetch).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [date, user, revision, day.data?.report?.id]);
  useEffect(() => {
    setSuggestions(null);
    setEmptyDraft("");
    setVolunteer(false);
  }, [date, user]);

  const draftMatchesSelection = draftScope.date === date && draftScope.user === (user || "");
  const pending = useMemo(
    () => pendingSuggestions(draftMatchesSelection ? (suggestions ?? []) : [], items),
    [draftMatchesSelection, suggestions, items]
  );
  if (accessLoading || meta.isLoading) return <Skeleton rows={6} />;
  if (meta.isError)
    return (
      <EmptyState
        title="گزارش روزانه در دسترس نیست"
        description={errorMessage(meta.error, "خواندن تنظیمات گزارش ممکن نشد.")}
      />
    );
  if (!access?.can("DailyReport.Submit") && !access?.can("DailyReport.Team.View") && !access?.can("Report.ViewAll"))
    return <Navigate to="/" replace />;
  if (day.isError)
    return (
      <EmptyState
        title="گزارش در دسترس نیست"
        description={errorMessage(day.error, "این گزارش پیدا نشد یا اجازهٔ دیدن آن را ندارید.")}
      />
    );
  if (!day.data) return <Skeleton rows={6} />;
  const data = day.data;
  const recordedMinutes = new Intl.NumberFormat("fa-IR");
  const hiddenWork = data.recorded_work?.filter((row) => !row.id) ?? [];
  const editable = data.can.edit;
  const lines = editable ? items : (data.report?.items ?? []);
  const hideForm = data.requirement === "not_required" && !data.report && !volunteer;
  const badge = dayBadge(data);
  const go = (next: string) => {
    const copy = new URLSearchParams(params);
    copy.set("date", next);
    setParams(copy, { replace: Boolean(location.state?.fromReports), state: location.state });
  };
  const submit = (final: boolean) => {
    const problems = itemErrors(items, true);
    setErrors(problems);
    if (problems.length) return;
    save.mutate(savePayload(items, data, final));
  };
  const addEvent = (event: DayEvent) =>
    setItems((rows) => [
      ...rows,
      {
        ...emptyItem("done", `شرکت در ${event.kind_label} «${event.title}»`),
        source_kind: "event",
        source_id: event.id,
        start_time: event.starts_at.slice(0, 10) === event.ends_at.slice(0, 10) ? event.starts_at.slice(11, 16) : null,
        end_time: event.starts_at.slice(0, 10) === event.ends_at.slice(0, 10) ? event.ends_at.slice(11, 16) : null,
      },
    ]);

  return (
    <div className="dr-page" dir="rtl">
      <PageHeader
        eyebrow="گزارش روزانه"
        title={data.is_mine ? "گزارش کار روزانهٔ من" : `گزارش روزانهٔ ${data.person.name}`}
        description="کارهای انجام‌شده، در حال انجام، مانع‌ها و گام بعدی را سریع ثبت کنید. مرخصی و برنامهٔ تقویم خودکار نمایش داده می‌شود."
        actions={
          <>
            {location.state?.fromReports ? (
              <button type="button" className="button button-secondary" onClick={() => navigate(-1)}>
                بازگشت به گزارش‌ها
              </button>
            ) : user ? (
              <Link
                className="button button-secondary"
                to={meta.data?.can.team ? `/daily-report/team?date=${date}` : "/reports"}
              >
                بازگشت به گزارش‌ها
              </Link>
            ) : null}
            {meta.data?.can.team && (
              <Link className="button button-secondary" to="/daily-report/team">
                <Users size={16} /> گزارش تیم
              </Link>
            )}
            {data.report?.status === "submitted" && (access.can("Report.View") || access.can("Report.ViewAll")) && (
              <Link className="button button-secondary" to={`/reports/source/daily_report_items?date=${data.date}`}>
                <FileBarChart size={16} /> مشاهده در گزارش‌ها
              </Link>
            )}
            <Link className="button button-ghost" to="/daily-report/settings">
              <BellRing size={16} /> یادآوری
            </Link>
          </>
        }
      />
      <div className="dr-daybar">
        <button type="button" className="icon-button" aria-label="روز قبل" onClick={() => go(shiftDate(date, -1))}>
          <ChevronRight size={18} />
        </button>
        <div className="dr-date">
          <PersianDateInput
            id="daily-report-date"
            label="روز گزارش"
            value={date}
            onChange={(value) => value && go(value)}
          />
        </div>
        <button
          type="button"
          className="icon-button"
          aria-label="روز بعد"
          disabled={date >= data.today}
          onClick={() => go(shiftDate(date, 1))}
        >
          <ChevronLeft size={18} />
        </button>
        <span className="dr-weekday">
          {data.weekday} {data.date_text}
        </span>
        <Pill tone={badge.tone}>{badge.label}</Pill>
        {data.report?.is_late && data.report.status === "submitted" && <Pill tone="warning">دیرهنگام</Pill>}
      </div>
      <LeaveBanner leaves={data.leaves} />
      {Boolean(data.recorded_work?.length) && (
        <section className="dr-notice" aria-label="زمان ثبت‌شدهٔ انجام تیکت‌ها">
          <strong>انجام تیکت در این روز</strong>
          <ul>
            {data.recorded_work
              ?.filter((row) => row.id)
              .map((row) => (
                <li key={row.id}>
                  {row.number && `${row.number} · `}
                  {row.title} · {recordedMinutes.format(row.seconds / 60)} دقیقهٔ کاری
                </li>
              ))}
            {hiddenWork.length > 0 && (
              <li>
                تیکت‌های خارج از دسترسی شما ·{" "}
                {recordedMinutes.format(hiddenWork.reduce((sum, row) => sum + row.seconds, 0) / 60)} دقیقهٔ کاری
              </li>
            )}
          </ul>
          {data.recorded_work_warning && <p role="status">مجموع مدت خالص ثبت‌شده از ساعت کاری این روز بیشتر است.</p>}
        </section>
      )}
      <AbsenceBanner absences={data.absences ?? []} />
      <LockNotice day={data} />
      {data.report && !data.report.items.length && !data.report.restricted_item_count && (
        <p className="dr-notice">برای این گزارش توضیحی ثبت نشده است.</p>
      )}
      {!!data.report?.restricted_item_count && (
        <p className="dr-notice">{toFa(data.report.restricted_item_count)} مورد از گزارش محدودیت دسترسی دارد.</p>
      )}
      {data.requirement === "off" && !data.report && <p className="dr-notice">{data.requirement_text}</p>}
      {data.requirement === "future" && <p className="dr-notice">{data.requirement_text}</p>}
      <div className="dr-layout">
        <div className="dr-main">
          {hideForm ? (
            <FullLeaveNotice onVolunteer={() => setVolunteer(true)} volunteering={volunteer} />
          ) : (
            <>
              {editable && (
                <div className="dr-toolbar">
                  <Button
                    variant="secondary"
                    icon={Sparkles}
                    disabled={draft.isPending}
                    onClick={() =>
                      draft.mutate(undefined, {
                        onSuccess: (result) => {
                          setDraftScope({ date: result.date, user: user || "" });
                          setSuggestions(result.suggestions);
                          setEmptyDraft(result.empty ?? "");
                        },
                      })
                    }
                  >
                    ساخت پیش‌نویس برای روز انتخاب‌شده
                  </Button>
                  <Button
                    variant="secondary"
                    icon={Copy}
                    disabled={previous.isPending}
                    onClick={() =>
                      previous.mutate(undefined, {
                        onSuccess: (result) =>
                          result.previous
                            ? setItems((rows) => [...rows, ...itemsFromPrevious(result.previous!.items)])
                            : setErrors(["گزارش ثبت‌شدهٔ قبلی پیدا نشد."]),
                      })
                    }
                  >
                    کپی از گزارش قبلی
                  </Button>
                  <TemplatesMenu items={items} onUse={(row) => setItems((rows) => [...rows, row])} />
                </div>
              )}
              {suggestions && draftMatchesSelection && (
                <section className="dr-suggestions" aria-label="پیشنهادهای پیش‌نویس">
                  <header>
                    <h3>پیشنهاد از فعالیت‌های ثبت‌شدهٔ همین روز</h3>
                    <small>هر پیشنهاد فقط پس از «نگه‌دار» و ذخیرهٔ گزارش ثبت می‌شود.</small>
                  </header>
                  {emptyDraft && !pending.length && <p className="dr-muted">{emptyDraft}</p>}
                  {!emptyDraft && !pending.length && <p className="dr-muted">همهٔ پیشنهادها بررسی شد.</p>}
                  {pending.map((suggestion) => (
                    <SuggestionCard
                      key={suggestion.key}
                      suggestion={suggestion}
                      onKeep={(text) => setItems((rows) => [...rows, itemFromSuggestion(suggestion, text)])}
                      onDrop={() => setSuggestions((rows) => (rows ?? []).filter((row) => row.key !== suggestion.key))}
                    />
                  ))}
                </section>
              )}
              <div className="dr-sections">
                {[
                  ...KINDS,
                  ...(["blocker", "next_step"] as const)
                    .filter((kind) => lines.some((item) => item.kind === kind))
                    .map((code) => ({ code })),
                ].map((kind) => (
                  <ItemSection
                    key={kind.code}
                    kind={kind.code}
                    items={itemsOf(lines, kind.code)}
                    disabled={!editable}
                    options={options.data}
                    onSearch={setQuery}
                    dateText={data.date_text}
                    reportDate={data.date}
                    onChange={(next) => setItems((rows) => [...rows.filter((row) => row.kind !== kind.code), ...next])}
                  />
                ))}
              </div>
              {errors.length > 0 && (
                <ul className="dr-errors" role="alert">
                  {errors.map((error) => (
                    <li key={error}>{error}</li>
                  ))}
                </ul>
              )}
              {editable && (
                <div className="dr-actions">
                  <Button onClick={() => submit(true)} disabled={save.isPending}>
                    {data.report?.status === "submitted" ? "ثبت اصلاح" : "ثبت گزارش"}
                  </Button>
                  <Button variant="secondary" onClick={() => submit(false)} disabled={save.isPending}>
                    {data.report?.status === "submitted" ? "ذخیرهٔ تغییرات" : "ذخیرهٔ پیش‌نویس"}
                  </Button>
                  <small className="dr-muted">
                    مهلت ثبت بدون «دیرهنگام»: {data.deadline_text} · ویرایش و ذخیره بدون محدودیت زمانی
                  </small>
                </div>
              )}
            </>
          )}
          {data.report && (
            <section className="dr-history-box">
              <button
                type="button"
                className="dr-link-button"
                onClick={() => setShowHistory(!showHistory)}
                aria-expanded={showHistory}
              >
                <History size={15} aria-hidden="true" /> سابقهٔ اصلاح
              </button>
              {showHistory && (history.data ? <HistoryList events={history.data.events} /> : <Skeleton rows={2} />)}
            </section>
          )}
        </div>
        <DayContext day={data} canSuggest={editable && !hideForm} onAddEvent={addEvent} />
      </div>
    </div>
  );
}
