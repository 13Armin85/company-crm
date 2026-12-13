import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { AssistantAnswer } from "./api";
import { toFa } from "../utils";

export default function AssistantChart({
  data,
  kind,
}: {
  data: NonNullable<AssistantAnswer["chart"]>;
  kind?: AssistantAnswer["chart_kind"];
}) {
  const Chart = kind === "line" ? LineChart : BarChart;
  return (
    <div className="assistant-chart">
      <div aria-hidden="true">
        <ResponsiveContainer width="100%" height={200}>
          <Chart data={data.slice(0, 20)}>
            <CartesianGrid stroke="var(--border)" vertical={false} />
            <XAxis dataKey="label" tick={false} />
            <YAxis allowDecimals={false} tickFormatter={toFa} />
            <Tooltip />
            {kind === "line" ? (
              <Line dataKey="count" name="تعداد" stroke="var(--accent)" strokeWidth={2} isAnimationActive={false} />
            ) : (
              <Bar dataKey="count" name="تعداد" fill="var(--accent)" isAnimationActive={false} />
            )}
          </Chart>
        </ResponsiveContainer>
      </div>
      {data.length > 20 && <p>نمودار ۲۰ گروه اول را نمایش می‌دهد.</p>}
      <details>
        <summary>جدول گروه‌بندی</summary>
        <dl className="assistant-group-counts">
          {data.map(({ label, count }) => (
            <div key={label}>
              <dt>{label || "بدون مقدار"}</dt>
              <dd>{toFa(count)}</dd>
            </div>
          ))}
        </dl>
      </details>
    </div>
  );
}
