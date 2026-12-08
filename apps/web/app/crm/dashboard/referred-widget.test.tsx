import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { taskTableParams } from "../table-hooks";
import type { TaskTableOptions } from "../table-hooks";
import { tableQueryParams } from "../table-query";
import { emptyIssueFilters } from "../filter-rules";

const state = vi.hoisted(() => ({
  allowed: true,
  admin: false,
  rows: [] as object[],
  count: undefined as number | undefined,
  queries: [] as TaskTableOptions[],
}));
vi.mock("../api", async (original) => ({
  ...(await original<object>()),
  useWorkspaceAccess: () => ({ data: { is_admin: state.admin, can: () => state.allowed } }),
  useCurrentUser: () => ({ data: { id: "current-user", timeZone: "Asia/Tehran" } }),
}));
vi.mock("../table-hooks", async (original) => ({
  ...(await original<object>()),
  useTasksTable: (query: TaskTableOptions) => {
    expect(query.view).toBe("mine");
    expect(query.tab).toBe("referred");
    expect(query.unifiedTabs).toBe(true);
    state.queries.push(query);
    return { data: { rows: state.rows, count: state.count ?? state.rows.length }, isLoading: false };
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
    state.admin = false;
    state.rows = [];
    state.count = undefined;
    state.queries = [];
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
  it.each([false, true])("uses the personal tab's exact unfiltered request for admin=%s", (admin) => {
    state.admin = admin;
    render();
    const query = state.queries.at(-1)!;
    const tab = taskTableParams({
      view: "mine",
      tab: "referred",
      unifiedTabs: true,
      includeCounts: false,
      columnFilters: {},
      filters: emptyIssueFilters(),
      q: "",
      today: query.today,
    });
    expect(tableQueryParams(taskTableParams(query))).toEqual(tableQueryParams(tab));
    expect(tableQueryParams(tab)).toMatchObject({
      view: "mine",
      tabs: "unified",
      tab: "referred",
      include_counts: "false",
    });
  });
  it("keeps detailed statuses instead of collapsing them into their general category", () => {
    state.rows = [
      { id: "testing", name: "کار در حال تست", status: "In Progress", statusLabel: "در حال تست" },
      { id: "failed", name: "کار دارای خطای تست", status: "In Progress", statusCode: "test_failed" },
    ];
    const html = render();
    expect(html).toContain("در حال تست");
    expect(html).toContain("تست شده با خطا");
    expect(html).not.toContain("در حال انجام");
  });
  it("shows the complete personal-tab total when the widget displays only a preview", () => {
    state.rows = [{ id: "one", name: "تیکت اول", status: "Todo" }];
    state.count = 37;
    expect(render()).toContain("مشاهده همه (۳۷)");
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
