import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useSearchParams } from "react-router";
import { api, errorMessage, useWorkspaceAccess } from "../api";
import { useWorkflowInbox } from "../api/workflow";
import { PageHeader, Skeleton } from "../components";
import { ErrorNotice } from "../error-state";
import { useEngineCatalog, useEngineSlug } from "../engine/api";
import { recordHref } from "../leave/model";

type Scope = "mine" | "drafts" | "history" | "new" | "action";
interface RequestRow {
  id: string;
  entity: string;
  type: string;
  title: string;
  number: string;
  created_at: string;
  status: string;
  current_step: string;
  signed: boolean;
  path: string;
}

const tabs: { id: Scope; title: string; path: string }[] = [
  { id: "mine", title: "درخواست‌های من", path: "/correspondence" },
  { id: "new", title: "ایجاد درخواست", path: "/correspondence/new" },
  { id: "drafts", title: "پیش‌نویس‌ها", path: "/correspondence/drafts" },
  { id: "action", title: "موارد نیازمند اقدام", path: "/correspondence/action" },
  { id: "history", title: "تاریخچه", path: "/correspondence/history" },
];
const statusText: Record<string, string> = {
  draft: "پیش‌نویس",
  running: "در جریان",
  completed: "پایان‌یافته",
  cancelled: "لغوشده",
  error: "نیازمند بررسی",
  pending: "در انتظار تأیید",
  returned: "بازگشت برای اصلاح",
  approved: "تأییدشده",
  rejected: "ردشده",
};

function Requests({ scope }: { scope: "mine" | "drafts" | "history" }) {
  const slug = useEngineSlug();
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page") || 1) || 1);
  const query = useQuery({
    queryKey: ["correspondence-list", slug, scope, page],
    enabled: Boolean(slug),
    queryFn: async ({ signal }): Promise<{ results: RequestRow[]; count: number }> =>
      (await api.get(`/api/workspaces/${slug}/correspondence/requests/`, { params: { scope, page }, signal })).data,
  });
  if (query.isLoading) return <Skeleton rows={5} />;
  if (query.error) return <ErrorNotice message={errorMessage(query.error, "دریافت فهرست مکاتبات انجام نشد.")} />;
  const rows = query.data?.results || [];
  return (
    <section className="leave-card correspondence-list">
      {rows.length === 0 ? (
        <p className="workflow-muted">در این فهرست هنوز درخواستی ثبت نشده است.</p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.id}>
              <Link to={row.path}>
                <strong>{row.title}</strong>
                <span>
                  {row.type} · {row.number}
                </span>
                <small>{statusText[row.status] || "وضعیت نامشخص"}</small>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {(query.data?.count || 0) > 30 && (
        <div className="correspondence-pages">
          <button type="button" disabled={page <= 1} onClick={() => setParams({ page: String(page - 1) })}>
            قبلی
          </button>
          <span>صفحهٔ {page.toLocaleString("fa-IR")}</span>
          <button
            type="button"
            disabled={page * 30 >= (query.data?.count || 0)}
            onClick={() => setParams({ page: String(page + 1) })}
          >
            بعدی
          </button>
        </div>
      )}
    </section>
  );
}

function CreateRequest() {
  const catalog = useEngineCatalog();
  const types = (catalog.data?.entities ?? []).filter(
    (item) => item.is_active && item.internal_correspondence && !item.parent && item.can_create
  );
  // The filter creates a fresh array; this workspace targets a JS lib without toSorted.
  // oxlint-disable-next-line unicorn/no-array-sort
  types.sort((a, b) => (a.navigation_order ?? 0) - (b.navigation_order ?? 0) || a.title.localeCompare(b.title, "fa"));
  if (catalog.isLoading) return <Skeleton rows={3} />;
  if (catalog.error) return <ErrorNotice message={errorMessage(catalog.error, "دریافت نوع‌های درخواست انجام نشد.")} />;
  return (
    <section className="leave-card correspondence-list">
      <h2>نوع درخواست را انتخاب کنید</h2>
      <p>مدیر می‌تواند نوع‌های جدید را در «طراحی فرم‌ها و جدول‌ها» بسازد و برای آن‌ها گردش‌کار منتشر کند.</p>
      <ul>
        <li>
          <Link to="/leave-requests">
            <strong>مرخصی</strong>
            <span>درخواست روزانه یا ساعتی</span>
          </Link>
        </li>
        {types.map((item) => (
          <li key={item.id}>
            <Link to={`/entities/${item.code}/new`}>
              <strong>{item.title}</strong>
              <span>{item.description}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ActionRequests() {
  const inbox = useWorkflowInbox();
  const catalog = useEngineCatalog();
  const codes = new Set(
    catalog.data?.entities.filter((item) => item.internal_correspondence).map((item) => item.code) || []
  );
  codes.add("leave_request");
  if (inbox.isLoading || catalog.isLoading) return <Skeleton rows={4} />;
  if (inbox.error) return <ErrorNotice message={errorMessage(inbox.error, "دریافت موارد نیازمند اقدام انجام نشد.")} />;
  if (catalog.error) return <ErrorNotice message={errorMessage(catalog.error, "دریافت نوع‌های مکاتبه انجام نشد.")} />;
  const rows = inbox.data?.steps.filter((item) => codes.has(item.entity)) || [];
  return (
    <section className="leave-card correspondence-list">
      {rows.length === 0 ? (
        <p className="workflow-muted">درخواست منتظر اقدام شما وجود ندارد.</p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.instance_id}>
              <Link to={recordHref(row.entity, row.record_id)}>
                <strong>{row.record_title}</strong>
                <span>
                  {row.entity_title} · {row.step_title}
                </span>
                {row.target_text && <small>مهلت: {row.target_text}</small>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function CorrespondencePage() {
  const pathname = useLocation().pathname;
  const scope: Scope = pathname.endsWith("/new")
    ? "new"
    : pathname.endsWith("/drafts")
      ? "drafts"
      : pathname.endsWith("/action")
        ? "action"
        : pathname.endsWith("/history")
          ? "history"
          : "mine";
  const { data: access } = useWorkspaceAccess();
  return (
    <div className="leave-page correspondence-page" dir="rtl">
      <PageHeader
        eyebrow="مکاتبات داخلی"
        title={tabs.find((item) => item.id === scope)?.title || "مکاتبات داخلی"}
        description="درخواست‌ها و تصمیم‌های شما با سابقهٔ قابل پیگیری نگهداری می‌شوند."
      />
      <nav className="correspondence-tabs" aria-label="بخش‌های مکاتبات داخلی">
        {tabs
          .filter((tab) => tab.id !== "action" || access?.can("Workflow.View"))
          .map((tab) => (
            <Link key={tab.id} to={tab.path} aria-current={scope === tab.id ? "page" : undefined}>
              {tab.title}
            </Link>
          ))}
      </nav>
      {scope === "new" ? <CreateRequest /> : scope === "action" ? <ActionRequests /> : <Requests scope={scope} />}
    </div>
  );
}
