export interface DashboardChartPoint {
  key?: string;
  label: unknown;
  value?: unknown;
  [key: string]: unknown;
}

/** Count charts use finite numeric values; keep the original grouping key for drilldown. */
export function chartValue(value: unknown): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function chartTotal(points: DashboardChartPoint[], series: string[] = []): number {
  return points.reduce(
    (total, point) =>
      total + (series.length ? series.reduce((sum, key) => sum + chartValue(point[key]), 0) : chartValue(point.value)),
    0
  );
}

export function chartPercent(value: unknown, total: number): number {
  return total > 0 ? Math.max(0, Math.min(100, (chartValue(value) / total) * 100)) : 0;
}

export function shortChartLabel(value: unknown): string {
  const text = String(value ?? "");
  return text.length > 14 ? `${text.slice(0, 13)}…` : text;
}
