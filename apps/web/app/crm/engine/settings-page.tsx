import { PageHeader, Skeleton } from "../components";
import { useWorkspaceAccess } from "../api";
import { DesignWorkspace } from "./design-workspace";
import { Link, Navigate } from "react-router";
import { useState } from "react";
import { NewPageDialog } from "./sidebar-pages";
import { useWorkflowMeta } from "../api/workflow";

function WorkflowCoverage() {
  const { data, isLoading } = useWorkflowMeta();
  const { data: access } = useWorkspaceAccess();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <details className="engine-workflow-coverage">
        <summary>پوشش گردش‌کار در بخش‌های برنامه</summary>
        <p>برای هر بخش، مسیر شروع، اقدام‌های فعلی و محدودیت تنظیم گردش‌کار مشخص شده است.</p>
        {isLoading ? (
          <Skeleton rows={2} />
        ) : data ? (
          <div
            className="engine-workflow-coverage-scroll"
            role="region"
            aria-label="ماتریس پشتیبانی گردش‌کار"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th>بخش یا نوع رکورد</th>
                  <th>وضعیت پشتیبانی</th>
                  <th>شروع</th>
                  <th>اقدام‌ها و محدودیت</th>
                  <th>تنظیم گردش‌کار</th>
                </tr>
              </thead>
              <tbody>
                {data.support_matrix.map((row) => (
                  <tr key={row.code}>
                    <th scope="row">{row.title}</th>
                    <td>
                      {
                        {
                          general: "قابل تنظیم در گردش‌کار عمومی",
                          dedicated: "مسیر اختصاصیِ قابل تنظیم",
                          unsupported: "فعلاً پشتیبانی نمی‌شود",
                        }[row.support]
                      }
                    </td>
                    <td>{row.start_event}</td>
                    <td>
                      {row.actions.length > 0 && <span>{row.actions.join("، ")}؛ </span>}
                      {row.reason}
                    </td>
                    <td>
                      {row.design_targets?.map((target) => (
                        <Link
                          key={target.code}
                          className="button button-ghost"
                          to={`/settings/engine?${new URLSearchParams({ page: target.code, tab: "workflow" })}`}
                        >
                          {target.title}
                        </Link>
                      ))}
                      {row.code === "internal_correspondence" &&
                        !row.design_targets?.length &&
                        access?.can("EntityType.Create") &&
                        access.can("FormDesigner.Publish") && (
                          <button type="button" className="button button-ghost" onClick={() => setCreating(true)}>
                            ساخت نوع مکاتبه
                          </button>
                        )}
                      {row.support === "unsupported" && "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p role="status">فهرست پشتیبانی گردش‌کار دریافت نشد؛ صفحه را دوباره بارگذاری کنید.</p>
        )}
      </details>
      {creating && (
        <NewPageDialog initialCategory="correspondence" designAfterCreate onClose={() => setCreating(false)} />
      )}
    </>
  );
}

export default function EngineSettingsPage() {
  const { data: access, isLoading } = useWorkspaceAccess();
  return (
    <div className="engine-settings">
      <PageHeader title="طراحی فرم‌ها و جدول‌ها" />
      {access?.can("FormDesigner.Publish") && (
        <Link className="button" to="/correspondence?settings=types">
          تنظیمات مکاتبات داخلی
        </Link>
      )}
      {isLoading ? (
        <Skeleton rows={6} />
      ) : !access?.is_admin && !access?.can("FormDesigner.Access") ? (
        <Navigate to="/entities" replace />
      ) : access.can("FormDesigner.View") ? (
        <DesignWorkspace />
      ) : (
        <p role="status">برای طراحی فرم‌ها و جدول‌ها از مدیر سامانه دسترسی بگیرید.</p>
      )}
      {!isLoading && access?.can("Workflow.View") && <WorkflowCoverage />}
    </div>
  );
}
