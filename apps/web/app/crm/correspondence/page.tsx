import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useSearchParams } from "react-router";
import { api, errorMessage, useWorkspaceAccess } from "../api";
import { useWorkflowInbox } from "../api/workflow";
import { PageHeader, Skeleton } from "../components";
import { ErrorNotice } from "../error-state";
import { useEngineCatalog, useEngineSlug } from "../engine/api";
import "./letters.css";
import { CreateRequest, TypesManager } from "./types";
import { CorrespondencePanel } from "../engine/correspondence-panel";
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
  requester: string;
  step_title: string;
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
  const search = params.get("q") || "";
  const type = params.get("type") || "";
  const query = useQuery({
    queryKey: ["correspondence-list", slug, scope, page, search, type],
    enabled: Boolean(slug),
    queryFn: async ({ signal }): Promise<{ results: RequestRow[]; count: number }> =>
      (
        await api.get(`/api/workspaces/${slug}/correspondence/requests/`, {
          params: { scope, page, q: search, type },
          signal,
        })
      ).data,
  });

  if (query.error) return <ErrorNotice message={errorMessage(query.error, "دریافت فهرست مکاتبات انجام نشد.")} />;
  const rows = query.data?.results || [];
  return (
    <section className="leave-card correspondence-list">
      <form
        className="workflow-actions"
        onSubmit={(event) => {
          event.preventDefault();
          const inputs = new FormData(event.currentTarget);
          setParams({ q: String(inputs.get("q") || ""), type: String(inputs.get("type") || "") });
        }}
      >
        <input aria-label="جست‌وجو" name="q" defaultValue={search} placeholder="عنوان یا شمارهٔ پیگیری" />
        <input aria-label="نوع مکاتبه" name="type" defaultValue={type} placeholder="نوع مکاتبه" />
        <button className="button">جست‌وجو</button>
      </form>
      <a
        href={`/api/workspaces/${slug}/correspondence/requests/?${new URLSearchParams({ scope, q: search, type, export: "xlsx" })}`}
      >
        خروجی Excel همین فیلتر
      </a>
      {query.isLoading ? (
        <Skeleton rows={3} />
      ) : rows.length === 0 ? (
        <p className="workflow-muted">در این فهرست هنوز درخواستی ثبت نشده است.</p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.id}>
              <Link to={row.path}>
                <strong>{row.title}</strong>
                <span>
                  {row.type} · {row.number} · {row.requester} · {row.step_title} ·{" "}
                  {new Date(row.created_at).toLocaleDateString("fa-IR")}
                </span>
                <small>{statusText[row.status] || "وضعیت نامشخص"}</small>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {(query.data?.count || 0) > 30 && (
        <div className="correspondence-pages">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setParams({ q: search, type, page: String(page - 1) })}
          >
            قبلی
          </button>
          <span>صفحهٔ {page.toLocaleString("fa-IR")}</span>
          <button
            type="button"
            disabled={page * 30 >= (query.data?.count || 0)}
            onClick={() => setParams({ q: search, type, page: String(page + 1) })}
          >
            بعدی
          </button>
        </div>
      )}
    </section>
  );
}

function ActionRequests() {
  const [params, setParams] = useSearchParams();
  const search = params.get("q") || "";
  const type = params.get("type") || "";
  const inbox = useWorkflowInbox();
  const catalog = useEngineCatalog();
  const codes = new Set(
    catalog.data?.entities.filter((item) => item.internal_correspondence).map((item) => item.code) || []
  );
  codes.add("leave_request");
  if (inbox.isLoading || catalog.isLoading) return <Skeleton rows={4} />;
  if (inbox.error) return <ErrorNotice message={errorMessage(inbox.error, "دریافت موارد نیازمند اقدام انجام نشد.")} />;
  if (catalog.error) return <ErrorNotice message={errorMessage(catalog.error, "دریافت نوع‌های مکاتبه انجام نشد.")} />;
  const rows =
    inbox.data?.steps.filter(
      (item) =>
        codes.has(item.entity) &&
        [item.record_title, item.requester, item.tracking].join(" ").includes(search) &&
        item.entity_title.includes(type)
    ) || [];
  return (
    <section className="leave-card correspondence-list">
      <form
        className="workflow-actions"
        onSubmit={(event) => {
          event.preventDefault();
          const inputs = new FormData(event.currentTarget);
          setParams({ q: String(inputs.get("q") || ""), type: String(inputs.get("type") || "") });
        }}
      >
        <input aria-label="جست‌وجو" name="q" defaultValue={search} placeholder="عنوان یا شمارهٔ پیگیری" />
        <input aria-label="نوع مکاتبه" name="type" defaultValue={type} placeholder="نوع مکاتبه" />
        <button className="button">جست‌وجو</button>
      </form>
      {rows.length === 0 ? (
        <p className="workflow-muted">درخواست منتظر اقدام شما وجود ندارد.</p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.instance_id}>
              <Link to={recordHref(row.entity, row.record_id)}>
                <strong>{row.record_title}</strong>
                <span>
                  {row.entity_title} · {row.step_title} · {row.requester} · {row.tracking}
                  {row.amount && " · " + Number(row.amount).toLocaleString("fa-IR") + " ریال"}
                </span>
                {row.target_text && <small>مهلت: {row.target_text}</small>}
              </Link>
              {row.entity !== "leave_request" && (
                <details>
                  <summary>{row.approval ? "تأیید یا رد" : "خلاصه و اقدام"}</summary>
                  <CorrespondencePanel code={row.entity} recordId={row.record_id} title={row.record_title} />
                </details>
              )}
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
  const managing = useSearchParams()[0].get("settings") === "types" && access?.can("FormDesigner.Publish");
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
            <Link key={tab.id} to={tab.path} aria-current={!managing && scope === tab.id ? "page" : undefined}>
              {tab.title}
            </Link>
          ))}
        {access?.can("FormDesigner.Publish") && (
          <Link to="/correspondence?settings=types" aria-current={managing ? "page" : undefined}>
            تنظیمات مکاتبات داخلی
          </Link>
        )}
      </nav>
      {managing ? (
        <TypesManager />
      ) : scope === "new" ? (
        <CreateRequest />
      ) : scope === "action" ? (
        <ActionRequests />
      ) : (
        <Requests scope={scope} />
      )}
    </div>
  );
}
