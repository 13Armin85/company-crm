import { Link } from "react-router";
import { useTasksTable } from "../table-hooks";
import { useWorkspaceAccess } from "../api";
import { Skeleton } from "../components";
import { persianDate, toFa } from "../utils";
import { stateNameFa } from "../issue-status";

export function ReferredWidget({ rows = 8 }: { rows?: number }) {
  const limit = Number.isFinite(rows) ? Math.min(50, Math.max(1, Math.floor(rows))) : 8;
  const { data: access } = useWorkspaceAccess();
  const table = useTasksTable({
    view: "mine",
    tab: "referred",
    q: "",
    today: "",
    page: 1,
    pageSize: limit <= 10 ? 10 : limit <= 25 ? 25 : 50,
    enabled: access?.can("Issue.View") === true,
  });
  if (access?.can("Issue.View") !== true) return null;
  return (
    <section className="dashboard-referred-widget" aria-label="ارجاع شده توسط من">
      <header className="content-toolbar">
        <Link className="button button-secondary" to="/my-work?tab=referred">
          مشاهده همه ({toFa(table.data?.count ?? 0)})
        </Link>
      </header>
      {table.isLoading ? (
        <Skeleton rows={2} />
      ) : table.error ? (
        <button className="button button-secondary" onClick={() => void table.refetch()}>
          دریافت دوبارهٔ ارجاع‌ها
        </button>
      ) : !table.data?.rows.length ? (
        <p>هنوز تیکتی ارجاع نداده‌اید.</p>
      ) : (
        <ul className="dashboard-referred-list">
          {table.data.rows.slice(0, limit).map((issue) => (
            <li key={issue.id}>
              <Link className="crm-truncate" to={`/entities/ticket/${issue.id}`}>
                {issue.name}
              </Link>
              <span>{issue.assignee?.displayName || "بدون مسئول"}</span>
              <span>{stateNameFa(issue.status)}</span>
              <span>{persianDate(issue.dueDate)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
