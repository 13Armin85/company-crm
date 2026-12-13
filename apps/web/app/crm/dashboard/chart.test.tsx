import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DashboardChart, DashboardChartTooltip } from "./chart";
import { chartPercent, chartTotal, chartValue, shortChartLabel } from "./chart-model";

describe("dashboard chart values and accessible presentation", () => {
  it("totals stacked counts without relying on a nonexistent value field", () => {
    expect(
      chartTotal(
        [
          { label: "a", todo: 3, done: 2 },
          { label: "b", done: 4 },
        ],
        ["todo", "done"]
      )
    ).toBe(9);
    expect(
      chartTotal([
        { label: "a", value: 0 },
        { label: "b", value: 6 },
      ])
    ).toBe(6);
    expect(chartValue(undefined)).toBe(0);
    expect(chartValue(Infinity)).toBe(0);
    expect(chartPercent(5, 0)).toBe(0);
    expect(chartPercent(150, 100)).toBe(100);
    expect(chartPercent(-5, 100)).toBe(0);
    expect(shortChartLabel("عنوان بسیار طولانی برای نمایش")).toHaveLength(14);
  });
  it.each(["bar", "line", "pie", "donut"])("keeps every full label and exact count readable for %s", (variant) => {
    const markup = renderToStaticMarkup(
      <DashboardChart
        title="آمار کارها"
        points={[
          { label: "todo", value: 3 },
          { label: "custom", value: 2 },
        ]}
        labels={{ custom: "موضوع بلند سفارشی" }}
        variant={variant}
        onSelect={() => {}}
      />
    );
    expect(markup).toContain('aria-label="آمار کارها"');
    expect(markup).toContain("موضوع بلند سفارشی");
    expect(markup).toContain("مجموع");
    expect(markup).toContain("۵");
    expect(markup).toContain("۳");
    expect(markup).toContain("مشاهدهٔ داده‌های نمودار");
    expect(markup).toContain('<button type="button">موضوع بلند سفارشی</button>');
  });
  it("keeps distinct stacked series names and totals in the legend and table", () => {
    const markup = renderToStaticMarkup(
      <DashboardChart
        points={[{ label: "project", alpha: 3, beta: 2 }]}
        variant="stacked"
        series={["alpha", "beta"]}
        seriesLabels={{ alpha: "باز", beta: "انجام شده" }}
      />
    );
    expect(markup).toContain("باز");
    expect(markup).toContain("انجام شده");
    expect(markup).toContain("۵");
    expect(markup).toContain("۳");
    expect(markup).toContain("۲");
  });
  it("shows a zero state instead of an empty pie and escapes tooltip text", () => {
    expect(renderToStaticMarkup(<DashboardChart points={[{ label: "todo", value: 0 }]} variant="pie" />)).toContain(
      "هنوز مقداری ثبت نشده"
    );
    const tooltip = renderToStaticMarkup(
      <DashboardChartTooltip
        active
        payload={[{ value: 1200, name: "value", payload: { displayLabel: "<script>unsafe</script>" } }]}
      />
    );
    expect(tooltip).toContain("۱٬۲۰۰");
    expect(tooltip).toContain("تعداد");
    expect(tooltip).toContain("&lt;script&gt;unsafe&lt;/script&gt;");
    expect(renderToStaticMarkup(<DashboardChartTooltip active={false} />)).toBe("");
  });
  it("gives each person room in the horizontal workload chart", () => {
    const markup = renderToStaticMarkup(
      <DashboardChart points={Array.from({ length: 20 }, (_, i) => ({ label: `فرد ${i}`, value: i }))} horizontal />
    );
    expect(markup).toContain("dashboard-chart-viewport is-horizontal");
    expect(markup).toContain("height:640px");
    expect(markup).toContain("فرد ۱۹");
  });
});
