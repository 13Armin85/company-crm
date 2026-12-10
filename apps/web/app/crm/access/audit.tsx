import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, RefreshCw, ShieldCheck } from "lucide-react";
import { api, errorMessage, useCurrentUser, useWorkspaceAccess } from "../api";
import { Button, SearchBox, Skeleton } from "../components";
import { ErrorNotice } from "../error-state";
import { useUIStore } from "../store";
import { useDebouncedValue } from "../table-query";
import { persianDate, toFa } from "../utils";
import "../../../styles/access-audit.css";

export type AuditSnapshot = Record<string, unknown> | null;
export interface AccessAuditEvent {
  id: string;
  created_at: string;
  title: string;
  action: string;
  actor: { id: string; name: string };
  subject: { id: string; name: string; kind: string };
  before: AuditSnapshot;
  after: AuditSnapshot;
  before_known: boolean;
  changes: Record<string, unknown>;
}
interface AuditPage {
  results: AccessAuditEvent[];
  next_cursor: string | null;
  server_now: string;
  actions: Record<string, string>;
}
const labels: Record<string, string> = {
  permissions: "مجوز",
  roles: "نقش",
  units: "واحد",
  responsibles: "مسئول پروژه",
  members: "عضو",
  delegates: "جانشین",
  manager: "مدیر",
  project_admins: "مدیر پروژه",
  guests: "مهمان پروژه",
};
export function auditDifferences(event: AccessAuditEvent) {
  const rows: { key: string; label: string; value: string; added: boolean }[] = [];
  if (!event.before_known) return rows;
  for (const [field, label] of Object.entries(labels)) {
    const old = event.before?.[field],
      current = event.after?.[field];
    const before = old && typeof old === "object" && !Array.isArray(old) ? (old as Record<string, unknown>) : {};
    const after =
      current && typeof current === "object" && !Array.isArray(current) ? (current as Record<string, unknown>) : {};
    for (const [key, value] of Object.entries(after))
      if (!(key in before)) rows.push({ key: `${field}:${key}:add`, label, value: String(value), added: true });
    for (const [key, value] of Object.entries(before))
      if (!(key in after)) rows.push({ key: `${field}:${key}:remove`, label, value: String(value), added: false });
  }
  if (
    event.before?.active !== event.after?.active &&
    (typeof event.before?.active === "boolean" || typeof event.after?.active === "boolean")
  )
    rows.push({
      key: "active",
      label: "وضعیت دسترسی",
      value: event.after?.active ? "فعال شد" : "غیرفعال شد",
      added: event.after?.active === true,
    });
  return rows;
}
export function AccessAuditRows({ events, timeZone }: { events: AccessAuditEvent[]; timeZone?: string }) {
  return (
    <div className="access-audit-list">
      {events.map((event) => {
        const changes = auditDifferences(event);
        const exception = event.after || event.before;
        return (
          <article key={event.id} className="access-audit-event">
            <div className="access-audit-event-head">
              <ShieldCheck size={18} />
              <strong>{event.title}</strong>
              <time dateTime={event.created_at}>
                {persianDate(event.created_at, {
                  year: "numeric",
                  hour: "2-digit",
                  minute: "2-digit",
                  second: "2-digit",
                  timeZone,
                })}
              </time>
            </div>
            <p>
              <b>{event.actor.name}</b>
              <span> ← </span>
              <span>{event.subject.name}</span>
            </p>
            {event.subject.kind === "role" && (
              <p className="access-audit-note">
                افراد مرتبط:{" "}
                {Object.values({
                  ...(event.before?.users as Record<string, string> | undefined),
                  ...(event.after?.users as Record<string, string> | undefined),
                }).join("، ") || "بدون عضو"}
              </p>
            )}
            {changes.length > 0 && (
              <details>
                <summary>{toFa(changes.length)} تغییر دسترسی</summary>
                <ul>
                  {changes.map((change) => (
                    <li key={change.key} className={change.added ? "is-added" : "is-removed"}>
                      <span>{change.added ? "افزوده شد" : "برداشته شد"}</span>
                      <b>
                        {change.label}: {change.value}
                      </b>
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {event.subject.kind === "exception" && (
              <p className="access-audit-note">
                {String(exception?.user_name || "")} · {String(exception?.name || "")} ·{" "}
                {exception?.effect === "DENY" ? "منع دسترسی" : "اجازهٔ دسترسی"}
                {!event.after && event.before_known ? " · حذف شد" : ""}
              </p>
            )}
            {!event.before_known && (
              <p className="access-audit-note">سابقهٔ قبلی؛ مقدار پیش از تغییر در این رکورد ثبت نشده است.</p>
            )}
          </article>
        );
      })}
    </div>
  );
}
export function AccessAuditPanel() {
  const slug = useUIStore((state) => state.workspaceSlug);
  const { data: access, isLoading: accessLoading } = useWorkspaceAccess();
  const { data: user } = useCurrentUser();
  const [query, setQuery] = useState("");
  const q = useDebouncedValue(query);
  const [action, setAction] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [previous, setPrevious] = useState<(string | null)[]>([]);
  const [live, setLive] = useState(true);
  const data = useQuery<AuditPage>({
    queryKey: ["access-audit", slug, q, action, cursor],
    enabled: Boolean(slug && access?.is_admin),
    retry: false,
    refetchInterval: (auditQuery) =>
      live &&
      !cursor &&
      access?.is_admin &&
      (auditQuery.state.error as { response?: { status?: number } } | null)?.response?.status !== 403
        ? 3000
        : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    queryFn: async ({ signal }): Promise<AuditPage> =>
      (
        await api.get(`/api/workspaces/${slug}/organization/access-log/`, {
          signal,
          params: { q, action: action || undefined, before: cursor || undefined },
        })
      ).data,
  });
  if (accessLoading) return <Skeleton rows={4} />;
  if (!access?.is_admin || (data.error as { response?: { status?: number } } | null)?.response?.status === 403)
    return <ErrorNotice message="مشاهدهٔ لاگ دسترسی‌ها فقط برای ادمین سامانه مجاز است." />;
  const reset = () => {
    setCursor(null);
    setPrevious([]);
  };
  return (
    <section className="access-audit" aria-label="لاگ دسترسی‌ها">
      <header>
        <div>
          <h2>
            <Activity size={20} />
            لاگ دسترسی‌ها
          </h2>
          <p>ثبت شخص انجام‌دهنده، گیرنده و تاریخ و ساعت تغییر</p>
        </div>
        <div className="access-audit-actions">
          <Button
            variant="secondary"
            onClick={() => {
              reset();
              setLive((value) => !value);
            }}
          >
            {live ? "توقف نمایش زنده" : "نمایش زنده"}
          </Button>
          <Button variant="secondary" icon={RefreshCw} disabled={data.isFetching} onClick={() => void data.refetch()}>
            به‌روزرسانی
          </Button>
        </div>
      </header>
      <div className="access-audit-toolbar">
        <SearchBox
          value={query}
          onChange={(value) => {
            setQuery(value);
            reset();
          }}
          placeholder="جستجوی شخص، نقش یا مجوز…"
        />
        <label>
          نوع تغییر
          <select
            value={action}
            onChange={(event) => {
              setAction(event.target.value);
              reset();
            }}
          >
            <option value="">همهٔ تغییرات</option>
            {Object.entries(data.data?.actions || {}).map(([key, title]) => (
              <option key={key} value={key}>
                {title}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="access-audit-status" role="status">
        {cursor ? "نمایش سوابق قدیمی‌تر" : live ? "نمایش زنده · به‌روزرسانی خودکار هر ۳ ثانیه" : "نمایش زنده متوقف است"}
        {data.data?.server_now &&
          ` · آخرین دریافت: ${persianDate(data.data.server_now, { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: user?.timeZone })}`}
      </p>
      <ErrorNotice message={data.error && errorMessage(data.error, "دریافت لاگ دسترسی‌ها انجام نشد")} />
      {data.isLoading ? (
        <Skeleton rows={5} />
      ) : data.data?.results.length ? (
        <AccessAuditRows events={data.data.results} timeZone={user?.timeZone} />
      ) : (
        !data.error && <p className="access-audit-empty">تغییر دسترسی‌ای برای این جستجو ثبت نشده است.</p>
      )}
      <footer className="access-audit-actions">
        <Button
          variant="secondary"
          disabled={!previous.length || data.isFetching}
          onClick={() => {
            setCursor(previous[previous.length - 1]);
            setPrevious((items) => items.slice(0, -1));
          }}
        >
          جدیدتر
        </Button>
        <Button
          variant="secondary"
          disabled={!data.data?.next_cursor || data.isFetching}
          onClick={() => {
            setPrevious((items) => [...items, cursor]);
            setCursor(data.data!.next_cursor);
          }}
        >
          قدیمی‌تر
        </Button>
        {cursor && (
          <Button variant="secondary" onClick={reset}>
            آخرین تغییرات
          </Button>
        )}
      </footer>
    </section>
  );
}
