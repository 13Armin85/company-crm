import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Bookmark, Copy, Plus, Send, Sparkles, Trash2 } from "lucide-react";
import { useSlug, errorMessage } from "../api/client";
import { useAccess } from "../access/api";
import { Button, PageHeader } from "../components";
import { ErrorState } from "../error-state";
import { useNavigationDocument } from "../navigation";
import { categoryUrl } from "../navigation-paths";
import { toFa } from "../utils";
import { saveDownload } from "../csv";
import {
  askAssistant,
  exportAssistant,
  restoreAnalysis,
  useAssistantCapabilities,
  useAssistantHistory,
  useAssistantInsights,
} from "./api";
import type { AssistantAnswer, Metric } from "./api";
import "../../../styles/assistant.css";

const AssistantChart = lazy(() => import("./chart"));
const timestamp = (value: string) =>
  new Intl.DateTimeFormat("fa-IR", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }).format(
    new Date(`${value.slice(0, 19)}Z`)
  );

export default function AssistantPage() {
  const slug = useSlug() ?? "";
  const navigation = useNavigationDocument();
  const access = useAccess(slug);
  const [params] = useSearchParams();
  const project = params.get("project") ?? "";
  const draft = /^[0-9a-f-]{36}$/i.test(project)
    ? `خلاصه پروژه «${project}»`
    : (params.get("question") ?? "").slice(0, 1000);
  const allowed =
    navigation?.categories.some((category) => category.id === "assistant") &&
    access.data?.can("Assistant.View") &&
    (access.data.can("Report.View") || access.data.can("Report.ViewAll"));

  if (!navigation || access.isPending) return <p role="status">در حال بررسی دسترسی…</p>;
  if (!allowed) return <ErrorState message="دستیار هوشمند در محدودهٔ دسترسی شما در دسترس نیست." />;
  return <Conversation key={`${slug}:${access.data?.permissions.join(",")}:${draft}`} slug={slug} initial={draft} />;
}

function Conversation({ slug, initial }: { slug: string; initial: string }) {
  const [params, setParams] = useSearchParams();
  const [question, setQuestion] = useState(initial);
  const [lastQuestion, setLastQuestion] = useState("");
  const [lastSavedId, setLastSavedId] = useState<string>();
  const [historyOpen, setHistoryOpen] = useState(false);
  const [answer, setAnswer] = useState<AssistantAnswer>();
  const [context, setContext] = useState<string>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const capabilities = useAssistantCapabilities(true);
  const history = useAssistantHistory(historyOpen);
  const showingInsights = params.get("tab") === "insights" && capabilities.data?.can_insights;
  useEffect(() => () => request.current?.abort(), []);

  function cancel() {
    request.current?.abort();
    request.current = null;
    setPending(false);
  }

  function startOver() {
    cancel();
    setAnswer(undefined);
    setContext(undefined);
    setQuestion("");
    setLastQuestion("");
    setLastSavedId(undefined);
    setError("");
    input.current?.focus();
  }

  async function submit(text: string, page?: number, savedId?: string) {
    const trimmed = text.trim();
    if ((!trimmed && !page) || (page && !context)) return;
    cancel();
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setError("");
    setAnswer(undefined);
    if (!page) {
      setLastQuestion(trimmed);
      setLastSavedId(savedId);
      setQuestion("");
    }
    try {
      const result = savedId
        ? await restoreAnalysis(slug, savedId, controller.signal)
        : await askAssistant(slug, { question: trimmed, context, page }, controller.signal);
      if (controller.signal.aborted) return;
      setAnswer(result);
      if (result.context || result.status === "forbidden") setContext(result.context);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(errorMessage(failure, "دریافت پاسخ ممکن نشد. دوباره تلاش کنید."));
        setContext(undefined);
      }
    } finally {
      if (request.current === controller) {
        request.current = null;
        setPending(false);
      }
    }
  }

  return (
    <section className="assistant-page" dir="rtl">
      <PageHeader
        title="دستیار هوشمند"
        actions={
          !showingInsights && (
            <Button variant="secondary" icon={Plus} onClick={startOver}>
              گفت‌وگوی جدید
            </Button>
          )
        }
      />
      <p className="assistant-subtitle">تحلیل داده‌های ثبت‌شده در محدودهٔ دسترسی شما</p>
      {capabilities.data?.can_insights && (
        <nav className="assistant-suggestions" aria-label="بخش‌های دستیار">
          <Button
            variant={showingInsights ? "ghost" : "secondary"}
            aria-current={!showingInsights ? "page" : undefined}
            onClick={() => setParams({})}
          >
            گفت‌وگو و تحلیل
          </Button>
          <Button
            variant={showingInsights ? "secondary" : "ghost"}
            aria-current={showingInsights ? "page" : undefined}
            onClick={() => {
              cancel();
              setParams({ tab: "insights" });
            }}
          >
            پیشنهادهای خودکار
          </Button>
        </nav>
      )}
      {showingInsights ? (
        <InsightsPanel
          ask={(text) => {
            setParams({});
            void submit(text);
          }}
        />
      ) : (
        <div className="assistant-workspace">
          <div className="assistant-conversation">
            {!lastQuestion && (
              <div className="assistant-welcome">
                <Sparkles aria-hidden="true" size={26} />
                <h2>چه چیزی را بررسی کنیم؟</h2>
                <p>پرسش خود را بنویسید یا یکی از پرسش‌های آماده را انتخاب کنید.</p>
              </div>
            )}
            {lastQuestion && (
              <p className="assistant-question">
                <bdi>{lastQuestion}</bdi>
              </p>
            )}
            {pending && <p role="status">در حال بررسی داده‌ها…</p>}
            {error && <ErrorState message={error} onRetry={() => void submit(lastQuestion, undefined, lastSavedId)} />}
            {answer && (
              <AnswerPanel
                key={answer.answer_id}
                answer={answer}
                onPage={(page) => void submit("", page)}
                ask={(text) => void submit(text)}
                onSave={async (token) => {
                  await history.save.mutateAsync(token);
                }}
              />
            )}
            <form
              className="assistant-form"
              onSubmit={(event) => {
                event.preventDefault();
                void submit(question);
              }}
            >
              <label htmlFor="assistant-question-input">پرسش شما</label>
              <textarea
                id="assistant-question-input"
                ref={input}
                value={question}
                maxLength={1000}
                rows={3}
                placeholder="مثلاً تیکت‌های فوری دیرکرده به تفکیک اولویت"
                onChange={(event) => setQuestion(event.target.value)}
              />
              <div className="assistant-actions">
                {pending ? (
                  <Button variant="secondary" onClick={cancel}>
                    توقف درخواست
                  </Button>
                ) : (
                  <Button icon={Send} type="submit" disabled={!question.trim()}>
                    ارسال پرسش
                  </Button>
                )}
                <small>{toFa(question.length)} از ۱۰۰۰ نویسه</small>
              </div>
            </form>
          </div>
          <aside className="assistant-topics" aria-label="پرسش‌های پیشنهادی">
            <h2>پرسش‌های پیشنهادی</h2>
            {capabilities.isPending && <p role="status">در حال دریافت پرسش‌ها…</p>}
            {capabilities.isError && (
              <ErrorState message="فهرست پرسش‌ها دریافت نشد." onRetry={() => void capabilities.refetch()} />
            )}
            {capabilities.data && (
              <>
                <div className="assistant-suggestions">
                  {["briefing.daily", "tickets.overdue", "daily.summary", "projects.list"].map((key) => {
                    const capability = capabilities.data.capabilities.find((item) => item.intent === key);
                    return (
                      capability && (
                        <Button
                          key={key}
                          variant="secondary"
                          disabled={pending}
                          onClick={() => void submit(capability.examples[0])}
                        >
                          {capability.title}
                        </Button>
                      )
                    );
                  })}
                </div>
                <details>
                  <summary>همهٔ پرسش‌های قابل اجرا</summary>
                  <div className="assistant-suggestions">
                    {capabilities.data.capabilities.map((item) => (
                      <Button
                        key={item.intent}
                        variant="ghost"
                        disabled={pending}
                        onClick={() => void submit(item.examples[0])}
                      >
                        {item.title}
                      </Button>
                    ))}
                  </div>
                </details>
              </>
            )}
            <p>برای فیلتر پروژه، نام یا شناسهٔ آن را در گیومه بگذارید. برای نمونه «تیکت‌های دیرکرده پروژه «سپهر»».</p>
            <details onToggle={(event) => setHistoryOpen(event.currentTarget.open)}>
              <summary>تحلیل‌های ذخیره‌شده</summary>
              {historyOpen && history.list.isPending && <p role="status">در حال دریافت تحلیل‌ها…</p>}
              {history.list.isError && <p role="alert">فهرست تحلیل‌ها دریافت نشد.</p>}
              {history.remove.isError && <p role="alert">حذف تحلیل ممکن نشد.</p>}
              {history.list.isSuccess && history.list.data.items.length === 0 && <p>تحلیل ذخیره‌شده‌ای ندارید.</p>}
              <ul className="assistant-saved-list">
                {history.list.data?.items.map((item) => (
                  <li key={item.id}>
                    <Button
                      variant="ghost"
                      disabled={pending}
                      onClick={() => void submit(item.title, undefined, item.id)}
                    >
                      {item.title}
                    </Button>
                    <Button
                      variant="ghost"
                      icon={Trash2}
                      aria-label={`حذف ${item.title}`}
                      disabled={history.remove.isPending}
                      onClick={() => history.remove.mutate(item.id)}
                    />
                  </li>
                ))}
              </ul>
            </details>
          </aside>
        </div>
      )}
    </section>
  );
}

function InsightsPanel({ ask }: { ask: (text: string) => void }) {
  const [state, setState] = useState("active");
  const { query, update } = useAssistantInsights();
  const items = (query.data?.insights ?? []).filter((item) => state === "all" || item.state === state);
  return (
    <section className="assistant-answer assistant-insights">
      <div className="assistant-actions">
        <h2>پیشنهادهای خودکار</h2>
        <label>
          وضعیت{" "}
          <select value={state} onChange={(event) => setState(event.target.value)}>
            <option value="active">فعال</option>
            <option value="acknowledged">دیده‌شده</option>
            <option value="snoozed">به‌تعویق‌افتاده</option>
            <option value="dismissed">کنارگذاشته‌شده</option>
            <option value="all">همه</option>
          </select>
        </label>
      </div>
      {query.isPending && <p role="status">در حال بررسی پیشنهادها…</p>}
      {query.isError && <ErrorState message="پیشنهادها دریافت نشد." onRetry={() => void query.refetch()} />}
      {update.isError && <p role="alert">تغییر وضعیت پیشنهاد ذخیره نشد.</p>}
      {query.isSuccess && !items.length && <p>پیشنهادی با این وضعیت وجود ندارد.</p>}
      {items.map((item) => (
        <div key={item.id} className="assistant-metric">
          <small>
            {item.severity === "high" ? "اولویت زیاد" : "نیازمند بررسی"} · {timestamp(item.detected_at)}
          </small>
          <MetricList metrics={[item]} ask={ask} />
          <div className="assistant-suggestions">
            {item.state === "active" ? (
              <>
                <Button
                  variant="secondary"
                  disabled={update.isPending}
                  onClick={() => update.mutate({ id: item.id, action: "acknowledge" })}
                >
                  دیده شد
                </Button>
                <Button
                  variant="ghost"
                  disabled={update.isPending}
                  onClick={() => update.mutate({ id: item.id, action: "snooze" })}
                >
                  تعویق یک‌روزه
                </Button>
                <Button
                  variant="ghost"
                  disabled={update.isPending}
                  onClick={() => update.mutate({ id: item.id, action: "dismiss" })}
                >
                  کنار گذاشتن
                </Button>
              </>
            ) : (
              <Button
                variant="secondary"
                disabled={update.isPending}
                onClick={() => update.mutate({ id: item.id, action: "reopen" })}
              >
                بازگرداندن
              </Button>
            )}
          </div>
        </div>
      ))}
    </section>
  );
}

function MetricList({ metrics, ask }: { metrics: Metric[]; ask: (text: string) => void }) {
  const navigation = useNavigationDocument();
  return (
    <div className="assistant-metrics">
      {metrics.map((metric) => (
        <div className="assistant-metric" key={metric.key}>
          <div>{metric.label}</div>
          <strong>{metric.value === null ? "در دسترس نیست" : `${toFa(metric.value)} ${metric.unit ?? ""}`}</strong>
          {metric.reason && <small>{metric.reason}</small>}
          {metric.method && <small>{metric.method}</small>}
          {metric.action && <p>{metric.action}</p>}
          {Boolean(metric.evidence?.length) && (
            <ul>
              {metric.evidence?.map(
                (row) =>
                  row.link && (
                    <li key={row.key}>
                      <Link to={categoryUrl(navigation, row.link)}>
                        {row.cells[1] || row.cells[0] || "مشاهدهٔ رکورد"}
                      </Link>
                    </li>
                  )
              )}
            </ul>
          )}
          {metric.question && (
            <Button variant="ghost" onClick={() => ask(metric.question!)}>
              جزئیات
            </Button>
          )}
        </div>
      ))}
    </div>
  );
}

export function AnswerPanel({
  answer,
  onPage,
  ask,
  onSave,
}: {
  answer: AssistantAnswer;
  onPage?: (page: number) => void;
  ask: (text: string) => void;
  onSave?: (token: string) => Promise<void>;
}) {
  const navigation = useNavigationDocument();
  const slug = useSlug() ?? "";
  const [copied, setCopied] = useState("");
  const [exportStatus, setExportStatus] = useState("");
  const [saveStatus, setSaveStatus] = useState("");
  const [saving, setSaving] = useState(false);
  const exportRequest = useRef<AbortController | null>(null);
  useEffect(() => () => exportRequest.current?.abort(), []);
  const table = answer.table;
  const canCopy = answer.status === "ok";
  async function saveAnalysis() {
    if (!answer.context || !onSave) return;
    setSaving(true);
    try {
      await onSave(answer.context);
      setSaveStatus("تحلیل برای هفت روز ذخیره شد.");
    } catch (failure) {
      setSaveStatus(errorMessage(failure, "ذخیرهٔ تحلیل انجام نشد."));
    } finally {
      setSaving(false);
    }
  }
  async function copySummary() {
    try {
      await navigator.clipboard.writeText(
        [
          answer.answer_fa,
          ...(answer.metrics ?? [])
            .filter((item) => item.value !== null)
            .map((item) => `${item.label} ${toFa(item.value ?? "")} ${item.unit ?? ""}`),
        ].join("\n")
      );
      setCopied("خلاصه کپی شد.");
    } catch {
      setCopied("کپی خلاصه ممکن نشد.");
    }
  }
  async function download(format: "csv" | "xlsx") {
    if (!answer.context || exportRequest.current) return;
    const controller = new AbortController();
    exportRequest.current = controller;
    setExportStatus("در حال آماده‌سازی خروجی…");
    try {
      const file = await exportAssistant(slug, answer.context, format, controller.signal);
      if (!controller.signal.aborted) {
        saveDownload(file, `assistant-report.${format}`);
        setExportStatus("");
      }
    } catch (failure) {
      if (!controller.signal.aborted) setExportStatus(errorMessage(failure, "دریافت خروجی ممکن نشد."));
    } finally {
      exportRequest.current = null;
    }
  }
  return (
    <article className="assistant-answer" aria-labelledby={`assistant-answer-${answer.answer_id}`}>
      <header className="assistant-actions">
        <h2 id={`assistant-answer-${answer.answer_id}`} role="status">
          {answer.answer_fa}
        </h2>
        {canCopy && (
          <Button icon={Copy} variant="ghost" onClick={() => void copySummary()}>
            کپی خلاصه
          </Button>
        )}
      </header>
      {copied && <span role="status">{copied}</span>}
      {answer.parts?.map((part) => (
        <div key={part.answer.answer_id} className="assistant-metric">
          <strong>{part.question}</strong>
          <AnswerPanel answer={part.answer} ask={ask} onSave={onSave} />
          {part.answer.context && (
            <Button variant="secondary" onClick={() => ask(part.question)}>
              باز کردن تحلیل
            </Button>
          )}
        </div>
      ))}
      <small>
        <time dateTime={answer.as_of}>{timestamp(answer.as_of)}</time>
        {answer.scope &&
          ` · ${answer.scope.all ? "همهٔ افراد مجاز" : answer.scope.team ? "تیم قابل مشاهده" : "دامنهٔ شخصی"}`}
        {answer.range && ` · ${answer.range.field} از ${toFa(answer.range.from_text)} تا ${toFa(answer.range.to_text)}`}
      </small>
      {Boolean(answer.metrics?.length) && <MetricList metrics={answer.metrics ?? []} ask={ask} />}
      {Boolean(answer.chart?.length) && (
        <Suspense fallback={<p role="status">در حال آماده‌سازی نمودار…</p>}>
          <AssistantChart data={answer.chart ?? []} kind={answer.chart_kind} />
        </Suspense>
      )}
      {table && table.rows.length > 0 && (
        <div className="assistant-result">
          <div className="assistant-table" role="region" aria-label="جدول نتیجه" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  {table.columns.map((column) => (
                    <th key={column.key} scope="col">
                      {column.label}
                    </th>
                  ))}
                  <th scope="col">رکورد</th>
                </tr>
              </thead>
              <tbody>
                {table.rows.map((row) => (
                  <tr key={row.key}>
                    {table.columns.map((column, cellIndex) => (
                      <td key={column.key}>
                        <bdi>{row.cells[cellIndex] == null ? "—" : toFa(row.cells[cellIndex])}</bdi>
                      </td>
                    ))}
                    <td>{row.link && <Link to={categoryUrl(navigation, row.link)}>مشاهده</Link>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {onPage && table.pages > 1 && (
            <div className="assistant-actions">
              <Button variant="secondary" disabled={table.page <= 1} onClick={() => onPage(table.page - 1)}>
                قبلی
              </Button>
              <span>
                صفحهٔ {toFa(table.page)} از {toFa(table.pages)}
              </span>
              <Button variant="secondary" disabled={table.page >= table.pages} onClick={() => onPage(table.page + 1)}>
                بعدی
              </Button>
            </div>
          )}
        </div>
      )}
      {answer.can_export && Boolean(table?.total) && (
        <div className="assistant-suggestions">
          <Button variant="secondary" onClick={() => void download("csv")}>
            خروجی CSV
          </Button>
          <Button variant="secondary" onClick={() => void download("xlsx")}>
            خروجی Excel
          </Button>
          {exportStatus && <span role="status">{exportStatus}</span>}
        </div>
      )}
      {answer.limitations?.map((limit) => (
        <p key={limit} className="assistant-subtitle">
          {limit}
        </p>
      ))}
      {onSave && answer.context && answer.status === "ok" && (
        <div className="assistant-suggestions">
          <Button icon={Bookmark} variant="secondary" disabled={saving} onClick={() => void saveAnalysis()}>
            ذخیرهٔ تحلیل
          </Button>
          {saveStatus && <span role="status">{saveStatus}</span>}
        </div>
      )}
      <div className="assistant-suggestions">
        {answer.links?.map((link) => (
          <Link className="button button-secondary" to={link.to} key={link.to}>
            {link.label}
          </Link>
        ))}
        {answer.followups?.map((text) => (
          <Button key={text} variant="secondary" onClick={() => ask(text)}>
            {text}
          </Button>
        ))}
        {answer.capabilities?.map((item) => (
          <Button key={item.intent} variant="secondary" onClick={() => ask(item.examples[0])}>
            {item.title}
          </Button>
        ))}
      </div>
    </article>
  );
}
