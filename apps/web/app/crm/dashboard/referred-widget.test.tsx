import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ allowed: true, rows: [] as object[] }));
vi.mock("../api", async (original) => ({
  ...(await original<object>()),
  useWorkspaceAccess: () => ({ data: { can: () => state.allowed } }),
}));
vi.mock("../table-hooks", () => ({
  useTasksTable: (query: { view: string; tab: string }) => {
    expect(query.view).toBe("mine");
    expect(query.tab).toBe("referred");
    return { data: { rows: state.rows, count: state.rows.length }, isLoading: false };
  },
}));
import { ReferredWidget } from "./referred-widget";
import { WidgetContent } from "./widget";

const render = () =>
  renderToStaticMarkup(
    <MemoryRouter>
      <ReferredWidget />
    </MemoryRouter>
  );
describe("sent referrals dashboard widget", () => {
  beforeEach(() => {
    state.allowed = true;
    state.rows = [];
  });
  it("links to the personal referral tab and explains an empty list", () => {
    const html = render();
    expect(html).toContain("ارجاع شده توسط من");
    expect(html).toContain("/my-work?tab=referred");
    expect(html).toContain("هنوز تیکتی ارجاع نداده‌اید");
  });
  it("shows the current receiver and status of previously referred work", () => {
    state.rows = [
      { id: "ticket-1", name: "درخواست آزمایش", assignee: { displayName: "همکار" }, status: "In Progress" },
    ];
    const html = render();
    expect(html).toContain("درخواست آزمایش");
    expect(html).toContain("همکار");
    expect(html).toContain("در حال انجام");
  });
  it("does not render without ticket view permission", () => {
    state.allowed = false;
    expect(render()).toBe("");
  });
  it("renders through the widget registry and respects the configured row limit", () => {
    state.rows = Array.from({ length: 4 }, (_, index) => ({
      id: `ticket-${index}`,
      name: `referral-${index}`,
      status: "Todo",
    }));
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <WidgetContent
          widget={{
            id: "optional",
            type: "referred-by-me",
            title: "ارجاع شده توسط من",
            x: 0,
            y: 0,
            w: 6,
            h: 3,
            config: { rows: 2 },
          }}
        />
      </MemoryRouter>
    );
    expect(html).toContain("referral-0");
    expect(html).toContain("referral-1");
    expect(html).not.toContain("referral-2");
    expect(html).not.toContain("<h2");
  });
});
