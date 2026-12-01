import { ScrollableTable } from "@plane/ui";
import { useEffect, useState } from "react";
import { ErrorState } from "../error-state";
import { Link, useNavigate } from "react-router";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { persianDate, plainText } from "../utils";
import { errorMessage } from "../api";
import { useWidgetData } from "./api";
import { DashboardCalendar } from "./calendar";
import { TeamWidget } from "./team";
import { ReferredWidget } from "./referred-widget";
import type { DashboardWidget } from "./types";
import {
  activityDescription,
  chartLabel,
  chartNumber,
  chartTooltipValue,
  tableRecordLabel,
  tableValueLabel,
} from "./chart-labels";
import { AutoScrollText } from "../auto-scroll-text";

const colors = ["#5865d9", "#33a187", "#e4a93a", "#d57577", "#8c76d4"];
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
  onSaveNote?: (text: string) => Promise<void>;
}) {
  return widget.type === "referred-by-me" ? (
    <ReferredWidget rows={Number(widget.config.rows || 8)} />
  ) : widget.type === "team-cards" ? (
    <TeamWidget />
  ) : widget.type === "calendar" ? (
    <DashboardCalendar widget={widget} />
  ) : (
    <DataWidget widget={widget} onSaveNote={onSaveNote} />
  );
}

function DataWidget({ widget, onSaveNote }: { widget: DashboardWidget; onSaveNote?: (text: string) => Promise<void> }) {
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
    const points = Array.isArray(data.points) ? (data.points as { label: string; value: number }[]) : [];
    if (!points.length) return <div className="dashboard-empty-small">داده‌ای برای نمودار وجود ندارد.</div>;
    const labels = (data.labels || {}) as Record<string, string>;
    const seriesLabels = (data.series_labels || {}) as Record<string, string>;
    const displayPoints = points.map((point) => ({ ...point, displayLabel: chartLabel(point.label, labels) }));
    const variant = String(data.chart || "bar");
    const openPoint = (point: { label?: unknown }) => {
      const field = String(widget.config.group_by || "");
      // The category report is not a form field: open the table unfiltered.
      if (field === "__work_category__") goTable();
      else if (field) goTable({ field, op: "eq", value: point.label ?? null });
      else goTable();
    };
    return (
      <div className="dashboard-chart">
        <ResponsiveContainer width="100%" height={210}>
          {variant === "pie" || variant === "donut" ? (
            <PieChart>
              <Pie
                data={displayPoints}
                dataKey="value"
                nameKey="displayLabel"
                innerRadius={variant === "donut" ? 48 : 0}
                outerRadius={85}
                onClick={(point) => openPoint(point)}
              >
                {points.map((_, index) => (
                  // eslint-disable-next-line react/no-array-index-key -- chart cells follow the data order.
                  <Cell fill={colors[index % colors.length]} key={index} />
                ))}
              </Pie>
              <Tooltip formatter={chartTooltipValue} />
            </PieChart>
          ) : variant === "line" ? (
            <LineChart
              data={displayPoints}
              onClick={(event) => {
                if (event?.activePayload?.[0]?.payload) openPoint(event.activePayload[0].payload);
              }}
            >
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="displayLabel" />
              <YAxis tickFormatter={chartNumber} />
              <Tooltip formatter={chartTooltipValue} />
              <Line dataKey="value" name="تعداد" stroke="#5865d9" strokeWidth={2} />
            </LineChart>
          ) : (
            <BarChart
              data={displayPoints}
              onClick={(event) => {
                if (event?.activePayload?.[0]?.payload) openPoint(event.activePayload[0].payload);
              }}
            >
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="displayLabel" />
              <YAxis tickFormatter={chartNumber} />
              <Tooltip formatter={chartTooltipValue} />
              {variant === "stacked" && Array.isArray(data.series) ? (
                (data.series as string[]).map((name, index) => (
                  <Bar
                    key={name}
                    dataKey={name}
                    name={chartLabel(name, seriesLabels)}
                    fill={colors[index % colors.length]}
                    stackId="total"
                  />
                ))
              ) : (
                <Bar dataKey="value" name="تعداد" fill="#5865d9" />
              )}
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    );
  }
  if (widget.type === "progress")
    return (
      <button className="dashboard-progress" onClick={() => goTable()}>
        <strong>{chartNumber(data.value ?? 0)}٪</strong>
        <span>
          <i style={{ width: `${Number(data.value || 0)}%` }} />
        </span>
        <small>
          {chartNumber(data.count ?? 0)} از {chartNumber(data.total ?? 0)}
        </small>
      </button>
    );
  if (widget.type === "age")
    return (
      <div className="dashboard-age">
        {["کمتر از یک روز", "۱ تا ۳ روز", "بیشتر از ۳ روز"].map((label, index) => (
          <button key={label} onClick={() => goTable()}>
            <span>{label}</span>
            <strong>{chartNumber((data.buckets as number[] | undefined)?.[index] ?? 0)}</strong>
          </button>
        ))}
      </div>
    );
  if (widget.type === "note") return <NoteWidget text={String(data.value || "")} onSave={onSaveNote} />;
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
      <div className="dashboard-chart">
        <ResponsiveContainer width="100%" height={210}>
          <BarChart data={items} layout="vertical">
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis type="number" tickFormatter={chartNumber} />
            <YAxis type="category" dataKey="name" width={90} />
            <Tooltip formatter={chartTooltipValue} />
            <Bar dataKey="count" name="تعداد" fill="#5865d9" />
          </BarChart>
        </ResponsiveContainer>
      </div>
    ) : (
      <div className="dashboard-empty-small">کاری ارجاع نشده است.</div>
    );
  return <div className="dashboard-empty-small">داده‌ای برای نمایش وجود ندارد.</div>;
}

export function NoteWidget({ text, onSave }: { text: string; onSave?: (text: string) => Promise<void> }) {
  const [draft, setDraft] = useState(text);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => setDraft(text), [text]);
  if (!onSave) return <p className="dashboard-note">{text || "یادداشتی ثبت نشده است."}</p>;
  return (
    <form
      className="dashboard-note-editor"
      onSubmit={async (event) => {
        event.preventDefault();
        if (saving || draft === text) return;
        setSaving(true);
        setError("");
        try {
          await onSave(draft);
        } catch {
          setError("ذخیره یادداشت انجام نشد. دوباره تلاش کنید.");
        } finally {
          setSaving(false);
        }
      }}
    >
      <textarea
        aria-label="یادداشت شخصی"
        placeholder="یادداشت خود را اینجا بنویسید…"
        value={draft}
        maxLength={10000}
        onChange={(event) => setDraft(event.target.value)}
      />
      <div>
        <button type="submit" disabled={saving || draft === text}>
          {saving ? "در حال ذخیره…" : "ذخیره یادداشت"}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
