import { useId } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { chartLabel, chartNumber } from "./chart-labels";
import { chartPercent, chartTotal, chartValue, shortChartLabel } from "./chart-model";
import type { DashboardChartPoint } from "./chart-model";
import "../../../styles/dashboard-charts.css";

const colors = ["#6366f1", "#14b8a6", "#f59e0b", "#f472b6", "#a78bfa", "#38bdf8", "#fb923c", "#94a3b8"];
const color = (index: number) => colors[index % colors.length];

export function DashboardChartTooltip({
  active,
  label,
  payload,
}: {
  active?: boolean;
  label?: unknown;
  payload?: readonly {
    value?: unknown;
    name?: unknown;
    dataKey?: unknown;
    color?: string;
    payload?: { displayLabel?: string; fill?: string };
  }[];
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="dashboard-chart-tooltip" dir="rtl">
      <strong>{payload[0]?.payload?.displayLabel || chartLabel(label)}</strong>
      {payload.map((item, index) => (
        <div key={String(item.dataKey ?? item.name)}>
          <span>
            <i style={{ background: item.color || item.payload?.fill || color(index) }} />
            {chartLabel(item.name === "value" || item.name === "count" ? "تعداد" : item.name)}
          </span>
          <b>{chartNumber(item.value)}</b>
        </div>
      ))}
    </div>
  );
}

export function DashboardChart({
  points,
  variant = "bar",
  labels = {},
  series = [],
  seriesLabels = {},
  title = "نمودار",
  horizontal = false,
  onSelect,
}: {
  points: DashboardChartPoint[];
  variant?: string;
  labels?: Record<string, string>;
  series?: string[];
  seriesLabels?: Record<string, string>;
  title?: string;
  horizontal?: boolean;
  onSelect?: (point: DashboardChartPoint) => void;
}) {
  const id = `chart-${useId().replace(/[^a-zA-Z0-9-]/g, "")}`;
  const stacked = variant === "stacked" && series.length > 0;
  const round = variant === "pie" || variant === "donut";
  const rows: (DashboardChartPoint & { value: number; displayLabel: string })[] = points.map((point) => ({
    ...point,
    value: chartValue(point.value),
    displayLabel: chartLabel(point.label, labels),
  }));
  const total = chartTotal(points, stacked ? series : []);
  const tooltip = (
    <Tooltip
      content={<DashboardChartTooltip />}
      cursor={round || variant === "line" ? false : { fill: "var(--chart-hover)" }}
    />
  );
  const pick = (event: { activePayload?: { payload?: DashboardChartPoint }[] } | null) => {
    const point = event?.activePayload?.[0]?.payload;
    if (point) onSelect?.(point);
  };
  const axis = {
    axisLine: false,
    tickLine: false,
    tick: { fill: "var(--text-secondary)", fontSize: 10 },
    tickMargin: 8,
  };
  return (
    <section className={`dashboard-chart dashboard-chart-v2${round ? " is-round" : ""}`} aria-label={title}>
      <div className="dashboard-chart-summary">
        <span>
          <small>مجموع</small>
          <strong>{chartNumber(total)}</strong>
        </span>
        <small>{chartNumber(rows.length)} گروه</small>
      </div>
      <div className={`dashboard-chart-viewport${horizontal ? " is-horizontal" : ""}`}>
        <div
          className="dashboard-chart-frame"
          dir="ltr"
          style={horizontal ? { height: Math.max(220, rows.length * 32) } : undefined}
        >
          {round && total <= 0 ? (
            <div className="dashboard-chart-zero">
              <strong>۰</strong>
              <span>هنوز مقداری ثبت نشده</span>
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              {round ? (
                <PieChart margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
                  <Pie
                    data={rows}
                    dataKey="value"
                    nameKey="displayLabel"
                    cx="50%"
                    cy="50%"
                    innerRadius={variant === "donut" ? "62%" : 0}
                    outerRadius="88%"
                    paddingAngle={rows.length > 1 ? 3 : 0}
                    cornerRadius={5}
                    stroke="var(--surface)"
                    strokeWidth={2}
                    isAnimationActive={false}
                    onClick={(point) => onSelect?.(point)}
                  >
                    {rows.map((point, index) => (
                      <Cell key={point.key ?? String(point.label)} fill={color(index)} />
                    ))}
                  </Pie>
                  {tooltip}
                </PieChart>
              ) : variant === "line" ? (
                <AreaChart data={rows} margin={{ top: 16, right: 12, bottom: 8, left: 0 }} onClick={pick}>
                  <defs>
                    <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={color(0)} stopOpacity={0.28} />
                      <stop offset="100%" stopColor={color(0)} stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="var(--border)" strokeDasharray="3 6" vertical={false} />
                  <XAxis {...axis} dataKey="displayLabel" tickFormatter={shortChartLabel} minTickGap={24} />
                  <YAxis {...axis} width={42} allowDecimals={false} tickFormatter={chartNumber} />
                  {tooltip}
                  <Area
                    type="monotone"
                    dataKey="value"
                    name="تعداد"
                    stroke={color(0)}
                    strokeWidth={3}
                    fill={`url(#${id})`}
                    dot={{ r: 3, strokeWidth: 2, fill: "var(--surface)" }}
                    activeDot={{ r: 5, stroke: "var(--surface)", strokeWidth: 2 }}
                    isAnimationActive={false}
                  />
                </AreaChart>
              ) : (
                <BarChart
                  data={rows}
                  layout={horizontal ? "vertical" : "horizontal"}
                  margin={{ top: 12, right: 12, bottom: 8, left: 0 }}
                  barCategoryGap="32%"
                  onClick={pick}
                >
                  <CartesianGrid
                    stroke="var(--border)"
                    strokeDasharray="3 6"
                    vertical={horizontal}
                    horizontal={!horizontal}
                  />
                  <XAxis
                    {...axis}
                    type={horizontal ? "number" : "category"}
                    dataKey={horizontal ? undefined : "displayLabel"}
                    tickFormatter={horizontal ? chartNumber : shortChartLabel}
                    minTickGap={24}
                    allowDecimals={false}
                  />
                  <YAxis
                    {...axis}
                    type={horizontal ? "category" : "number"}
                    dataKey={horizontal ? "displayLabel" : undefined}
                    width={horizontal ? 96 : 42}
                    tickFormatter={horizontal ? shortChartLabel : chartNumber}
                    allowDecimals={false}
                    interval={horizontal ? 0 : undefined}
                  />
                  {tooltip}
                  {stacked ? (
                    series.map((key, index) => (
                      <Bar
                        key={key}
                        dataKey={key}
                        name={chartLabel(key, seriesLabels)}
                        fill={color(index)}
                        stackId="total"
                        maxBarSize={32}
                        radius={index === series.length - 1 ? [5, 5, 0, 0] : 0}
                        isAnimationActive={false}
                      />
                    ))
                  ) : (
                    <Bar
                      dataKey="value"
                      name="تعداد"
                      fill={color(0)}
                      maxBarSize={32}
                      radius={horizontal ? [0, 6, 6, 0] : [6, 6, 0, 0]}
                      isAnimationActive={false}
                    />
                  )}
                </BarChart>
              )}
            </ResponsiveContainer>
          )}
          {variant === "donut" && total > 0 && (
            <div className="dashboard-donut-center">
              <strong>{chartNumber(total)}</strong>
              <small>مجموع</small>
            </div>
          )}
        </div>
      </div>
      {(round || stacked) && (
        <ul className="dashboard-chart-legend">
          {(stacked ? series : rows).map((entry, index) => {
            const point = typeof entry === "string" ? undefined : entry;
            const label = typeof entry === "string" ? chartLabel(entry, seriesLabels) : entry.displayLabel;
            return (
              <li key={typeof entry === "string" ? entry : (entry.key ?? String(entry.label))}>
                {point && onSelect ? (
                  <button type="button" onClick={() => onSelect(point)}>
                    <i style={{ background: color(index) }} />
                    <span>{label}</span>
                    <b>{chartNumber(point.value)}</b>
                    <small>{chartNumber(Math.round(chartPercent(point.value, total)))}٪</small>
                  </button>
                ) : (
                  <span className="dashboard-chart-series">
                    <i style={{ background: color(index) }} />
                    {label}
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <details className="dashboard-chart-data">
        <summary>مشاهدهٔ داده‌های نمودار</summary>
        <div className="dashboard-chart-data-scroll">
          <table>
            <caption className="sr-only">{title}</caption>
            <thead>
              <tr>
                <th>گروه</th>
                {(stacked ? series : ["value"]).map((key) => (
                  <th key={key}>{key === "value" && !stacked ? "تعداد" : chartLabel(key, seriesLabels)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((point) => (
                <tr key={point.key ?? String(point.label)}>
                  <th scope="row">
                    {onSelect ? (
                      <button type="button" onClick={() => onSelect(point)}>
                        {point.displayLabel}
                      </button>
                    ) : (
                      point.displayLabel
                    )}
                  </th>
                  {(stacked ? series : ["value"]).map((key) => (
                    <td key={key}>{chartNumber(chartValue(point[key]))}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
