import { PageHeader, Skeleton } from "../components";
import { useWorkspaceAccess } from "../api";
import { DesignWorkspace } from "./design-workspace";
import { Navigate } from "react-router";
import { useWorkflowMeta } from "../api/workflow";

function WorkflowCoverage() {
  const { data, isLoading } = useWorkflowMeta();
  return (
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
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p role="status">فهرست پشتیبانی گردش‌کار دریافت نشد؛ صفحه را دوباره بارگذاری کنید.</p>
      )}
    </details>
  );
}

export default function EngineSettingsPage() {
  const { data: access, isLoading } = useWorkspaceAccess();
  return (
    <div className="engine-settings">
      <PageHeader
        eyebrow="تنظیمات برنامه"
        title="طراحی فرم‌ها و جدول‌ها"
        description="بخش را انتخاب کنید و فرم یا جدول آن را تنظیم کنید."
      />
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
