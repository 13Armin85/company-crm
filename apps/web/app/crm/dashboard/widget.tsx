import { ScrollableTable } from "@plane/ui";
import { ErrorState } from "../error-state";
import { Link, useNavigate } from "react-router";
import { persianDate, plainText } from "../utils";
import { errorMessage } from "../api";
import { useWidgetData } from "./api";
import { DashboardCalendar } from "./calendar";
import { EventsWidget } from "./events";
import { TeamWidget } from "./team";
import { UnitReportsWidget } from "./unit-reports";
import { ReferredWidget } from "./referred-widget";
import type { DashboardWidget } from "./types";
import { dashboardNotes, NoteWidget } from "./notes";
import type { DashboardNote } from "./notes";
import { activityDescription, chartNumber, tableRecordLabel, tableValueLabel } from "./chart-labels";
import { AutoScrollText } from "../auto-scroll-text";
import { AssistantWidget } from "../assistant/widget";
import { DashboardChart } from "./chart";
import { chartPercent, chartValue } from "./chart-model";
import type { DashboardChartPoint } from "./chart-model";

const displayDate = (value: unknown) =>
  value
    ? persianDate(String(value), {
        year: "numeric",
        ...(String(value).includes("T") ? { hour: "2-digit" as const } : {}),
      })
    : "ثبت نشده";
const activityTime = (value: unknown) =>
  value ? persianDate(String(value), { year: "numeric", hour: "2-digit", minute: "2-digit" }) : "";

export function WidgetContent({
  widget,
  onSaveNote,
}: {
  widget: DashboardWidget;
  onSaveNote?: (notes: DashboardNote[]) => Promise<void>;
}) {
  return widget.type === "note" ? (
    <NoteWidget notes={dashboardNotes(widget.config)} onSave={onSaveNote} />
  ) : widget.type === "referred-by-me" ? (
    <ReferredWidget rows={Number(widget.config.rows || 8)} />
  ) : widget.type === "team-cards" ? (
    <TeamWidget />
  ) : widget.type === "unit-reports" ? (
    <UnitReportsWidget />
  ) : widget.type === "calendar" ? (
    <DashboardCalendar widget={widget} />
  ) : widget.type === "events" ? (
    <EventsWidget />
  ) : widget.type === "assistant" ? (
    <AssistantWidget />
  ) : (
    <DataWidget widget={widget} />
  );
}

function DataWidget({ widget }: { widget: DashboardWidget }) {
  const result = useWidgetData(widget);
  const navigate = useNavigate();
  const entity = String(widget.config.entity || "ticket");
  const goTable = (segment?: { field: string; op: string; value: unknown }) => {
    const params = new URLSearchParams();
    if (widget.config.view_id) params.set("view", String(widget.config.view_id));
    const filter = widget.config.filter;
    const combined = filter && segment ? { op: "and", rules: [filter, segment] } : segment || filter;
    if (combined) params.set("dashboard_filter", JSON.stringify(combined));
    navigate(`/entities/${entity}${params.size ? `?${params}` : ""}`);
  };
  if (result.isLoading)
    return (
      <div className="dashboard-widget-skeleton">
        <span />
        <span />
        <span />
      </div>
    );
  if (result.isError)
    return (
      <ErrorState
        message={errorMessage(result.error, `دریافت ویجت «${widget.title || widget.type}» انجام نشد`)}
        onRetry={() => void result.refetch()}
      />
    );
  const data = result.data || {};
  if (data.hidden) return <div className="dashboard-empty-small">دادهٔ این ویجت در دسترسی شما نیست.</div>;
  const rows = Array.isArray(data.results)
    ? (data.results as {
        id: string;
        number: string;
        title: string;
        values: Record<string, unknown>;
        display_values?: Record<string, string>;
      }[])
    : [];
  const items = Array.isArray(data.items) ? (data.items as Record<string, unknown>[]) : [];
  if (widget.type === "counter")
    return (
      <button className="dashboard-counter" onClick={() => goTable()}>
        <strong>{chartNumber(data.value ?? 0)}</strong>
        <span>
          {data.previous === null || data.previous === undefined
            ? "باز کردن جدول"
            : `دوره قبل: ${chartNumber(data.previous)}`}
        </span>
      </button>
    );
  if (widget.type === "table") {
    const headers = Array.isArray(data.headers) ? (data.headers as { field: string; title: string }[]) : [];
    return rows.length ? (
      <div className="dashboard-mini-table">
        <ScrollableTable>
          <thead>
            <tr>
              {headers.map((header) => (
                <th key={header.field}>{plainText(header.title)}</th>
              ))}
              <th>رکورد</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} draggable onDragStart={(event) => event.dataTransfer.setData("task-id", row.id)}>
                {headers.map((header) => (
                  <td key={header.field}>
                    <AutoScrollText>
                      {tableValueLabel(
                        header.field,
                        header.title,
                        row.values?.[header.field],
                        row.display_values?.[header.field]
                      )}
                    </AutoScrollText>
                  </td>
                ))}
                <td>
                  <Link to={`/entities/${entity}/${row.id}`}>
                    <AutoScrollText>{tableRecordLabel(row.title)}</AutoScrollText>
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </ScrollableTable>
      </div>
    ) : (
      <div className="dashboard-empty-small">رکوردی برای نمایش وجود ندارد.</div>
    );
  }
  if (["my-work", "approvals", "unassigned"].includes(widget.type))
    return rows.length ? (
      <div className="dashboard-mini-table">
        {rows.map((row) => (
          <div key={row.id} draggable onDragStart={(event) => event.dataTransfer.setData("task-id", row.id)}>
            <Link to={`/entities/${entity}/${row.id}`}>
              {plainText(row.number)} · {plainText(row.title)}
            </Link>
          </div>
        ))}
      </div>
    ) : (
      <div className="dashboard-empty-small">{String(data.empty || "رکوردی برای نمایش وجود ندارد.")}</div>
    );
  if (widget.type === "chart") {
    const points = Array.isArray(data.points) ? (data.points as DashboardChartPoint[]) : [];
    if (!points.length) return <div className="dashboard-empty-small">داده‌ای برای نمودار وجود ندارد.</div>;
    const labels = (data.labels || {}) as Record<string, string>;
    const seriesLabels = (data.series_labels || {}) as Record<string, string>;
    const variant = String(data.chart || "bar");
    const openPoint = (point: DashboardChartPoint) => {
      const field = String(widget.config.group_by || "");
      // The category report is not a form field: open the table unfiltered.
      if (field === "__work_category__") goTable();
      else if (field) goTable({ field, op: "eq", value: point.label ?? null });
      else goTable();
    };
    return (
      <DashboardChart
        points={points}
        variant={variant}
        labels={labels}
        series={Array.isArray(data.series) ? (data.series as string[]) : []}
        seriesLabels={seriesLabels}
        title={widget.title || "نمودار کارها"}
        onSelect={openPoint}
      />
    );
  }
  if (widget.type === "progress")
    return (
      <button className="dashboard-progress dashboard-progress-v2" onClick={() => goTable()}>
        <small>درصد پیشرفت</small>
        <strong>{chartNumber(data.value ?? 0)}٪</strong>
        <span>
          <i style={{ width: `${chartPercent(data.value, 100)}%` }} />
        </span>
        <small>
          {chartNumber(data.count ?? 0)} از {chartNumber(data.total ?? 0)}
        </small>
      </button>
    );
  if (widget.type === "age") {
    const buckets = Array.isArray(data.buckets) ? data.buckets.map(chartValue) : [];
    const total = buckets.reduce((sum, value) => sum + value, 0);
    return (
      <div className="dashboard-age dashboard-age-v2">
        {["کمتر از یک روز", "۱ تا ۳ روز", "بیشتر از ۳ روز"].map((label, index) => (
          <button key={label} onClick={() => goTable()}>
            <span>{label}</span>
            <strong>{chartNumber(buckets[index] ?? 0)}</strong>
            <span className={`dashboard-age-track is-${index}`} aria-hidden="true">
              <i
                style={{
                  width: `${chartPercent(buckets[index], total)}%`,
                }}
              />
            </span>
          </button>
        ))}
      </div>
    );
  }
  if (widget.type === "links")
    return (
      <div className="dashboard-links">
        {Array.isArray(data.value)
          ? (data.value as { title: string; href: string }[]).map((link, index) => (
              // eslint-disable-next-line react/no-array-index-key -- saved links have no ids.
              <Link key={index} to={link.href}>
                {plainText(link.title)}
              </Link>
            ))
          : null}
      </div>
    );
  if (widget.type === "activity")
    return (
      <div className="dashboard-mini-table">
        {items.length
          ? items.map((item) => (
              <div key={String(item.id)} className="dashboard-activity-item">
                {item.event === "record.deleted" ? (
                  <span>{activityDescription(item)}</span>
                ) : (
                  <Link to={`/entities/${entity}/${String(item.record_id)}`}>{activityDescription(item)}</Link>
                )}{" "}
                · <time dateTime={String(item.at)}>{activityTime(item.at)}</time>
              </div>
            ))
          : "فعالیتی ثبت نشده است."}
      </div>
    );
  if (widget.type === "absences")
    return (
      <div className="dashboard-mini-table">
        {items.length
          ? items.map((item, index) => (
              // eslint-disable-next-line react/no-array-index-key -- absence rows can repeat a user.
              <div key={index}>
                <Link to={`/entities/leave/${String(item.id)}`}>{plainText(item.name)}</Link> ·{" "}
                {plainText(item.reason || "بدون دلیل")} · بازگشت {displayDate(item.return_at)} · جانشین{" "}
                {String(item.substitute || "ندارد")}
              </div>
            ))
          : "غایب فعالی ثبت نشده است."}
      </div>
    );
  if (widget.type === "workload")
    return items.length ? (
      <DashboardChart
        points={items.map((item) => ({ key: String(item.user_id ?? item.name), label: item.name, value: item.count }))}
        horizontal
        title={widget.title || "حجم کار افراد"}
      />
    ) : (
      <div className="dashboard-empty-small">کاری ارجاع نشده است.</div>
    );
  return <div className="dashboard-empty-small">داده‌ای برای نمایش وجود ندارد.</div>;
}
