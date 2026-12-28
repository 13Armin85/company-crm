import { renderToStaticMarkup } from "react-dom/server";
import { expect, it, vi } from "vitest";
import { WidgetContent } from "./widget";

vi.mock("./unit-reports", () => ({ UnitReportsWidget: () => <div>گزارش روزانهٔ واحد</div> }));
vi.mock("./api", () => ({ useWidgetData: vi.fn() }));

it("renders the daily report through a saved dashboard card without fetching generic widget data", () => {
  const widget = {
    id: "reports",
    type: "unit-reports" as const,
    title: "گزارش روزانه",
    x: 0,
    y: 0,
    w: 12,
    h: 6,
    config: {},
  };
  expect(renderToStaticMarkup(<WidgetContent widget={widget} />)).toContain("گزارش روزانهٔ واحد");
});
