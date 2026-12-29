import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, createMemoryRouter, RouterProvider } from "react-router";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Issue, Member } from "./types";
import { WORK_LIST_TABS } from "./work-list-tabs";

// Server rendering uses Zustand's initial snapshot; supply the authenticated
// workspace explicitly so these tests exercise the table, not its loading gate.
vi.mock("./store", async (original) => {
  const actual = await original<typeof import("./store")>();
  return {
    ...actual,
    useUIStore: Object.assign(
      <T,>(selector: (value: ReturnType<typeof actual.useUIStore.getState>) => T) =>
        selector({ ...actual.useUIStore.getState(), workspaceSlug: "workspace" }),
      actual.useUIStore
    ),
  };
});

const state = vi.hoisted(() => ({
  issues: [] as Issue[],
  admin: false,
  canCreate: true,
  viewAll: false,
  viewUnprojected: false,
  manageRoles: false,
  tableCalls: [] as { view: string; tab: string }[],
  tableRequests: [] as {
    countsOnly?: boolean;
    enabled?: boolean;
    dashboardFilter?: string;
    dashboardView?: string;
    ticketTypes?: string[];
    workGroup?: string;
  }[],
  placeholder: false,
  loading: false,
}));
const user: Member = {
  id: "owner",
  displayName: "Receiver",
  email: "receiver@example.com",
  initials: "R",
  avatarColor: "#fff",
  role: "Member",
};
vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  useCurrentUser: () => ({ data: user, isLoading: false }),
  useWorkspaceAccess: () => ({
    data: {
      is_admin: state.admin,
      can: (code: string) =>
        code === "Role.Permission.Assign"
          ? state.admin || state.manageRoles
          : code === "Issue.ViewAll"
            ? state.admin || state.viewAll
            : code === "Issue.ViewUnprojected"
              ? state.admin || state.viewUnprojected
              : code === "Issue.ViewManagedProjects"
                ? state.admin
                : code !== "Issue.Create" || state.canCreate,
    },
    isLoading: false,
  }),
  useTaskHistory: () => ({ data: state.issues, isLoading: false }),
  useIssues: () => ({ data: state.issues, isLoading: false }),
  useProjects: () => ({ data: [], isLoading: false }),
  useMembers: () => ({ data: [user, { ...user, id: "recipient", displayName: "Recipient" }], isLoading: false }),
  useUpdateIssueStatus: () => ({ isPending: false, mutate: vi.fn() }),
  useReassignIssue: () => ({ isPending: false, mutate: vi.fn() }),
  useDeleteIssue: () => ({ isPending: false, mutate: vi.fn() }),
}));
vi.mock("./engine/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./engine/api")>()),
  useEngineCatalog: () => ({
    data: {
      entities: [
        { id: "root", code: "ticket", parent: null, is_active: true },
        { id: "phone", code: "ticket-phone", title: "تماس تلفنی", parent: "root", is_active: true },
        { id: "admin", code: "ticket-administrative", title: "اداری", parent: "root", is_active: true },
      ],
    },
    isLoading: false,
    isError: false,
  }),
}));
vi.mock("./table-hooks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./table-hooks")>();
  const { isCurrentReceivedIssue, isPersonalHistoryIssue } = await import("./task-access");
  // Mirrors the server's tab rules for these rendering tests.
  return {
    ...actual,
    useTasksTable: ({
      view,
      tab,
      ...request
    }: {
      view: "all" | "mine";
      tab: string;
      countsOnly?: boolean;
      enabled?: boolean;
    }) => {
      state.tableCalls.push({ view, tab });
      state.tableRequests.push(request);
      const mine = state.issues.filter((issue) => issue.assignee?.id === user.id || issue.senderId === user.id);
      const tabs: Record<string, Issue[]> =
        view === "mine"
          ? {
              in_progress: mine.filter((issue) => issue.status === "In Progress"),
              all: state.issues.filter((issue) => isPersonalHistoryIssue(issue, user.id) || issue.senderId === user.id),
              today: [],
              upcoming: [],
              done: mine.filter((issue) => issue.status === "Done"),
              history: state.issues.filter(
                (issue) => isPersonalHistoryIssue(issue, user.id) || issue.senderId === user.id
              ),
            }
          : state.admin
            ? { all: state.issues, in_progress: state.issues.filter((issue) => issue.status === "In Progress") }
            : {
                received: state.issues.filter((issue) => isCurrentReceivedIssue(issue, user.id)),
                history: state.issues.filter((issue) => isPersonalHistoryIssue(issue, user.id)),
                sent: state.issues.filter((issue) => issue.senderId === user.id && issue.assignee?.id !== user.id),
              };
      const rows = tabs[tab] ?? Object.values(tabs)[0];
      return {
        data: state.loading
          ? undefined
          : {
              rows,
              count: rows.length,
              page: 1,
              pages: 1,
              page_size: 25,
              tab_counts: Object.fromEntries(Object.entries(tabs).map(([key, value]) => [key, value.length])),
              stats: { completed_this_week: 0 },
            },
        isLoading: state.loading,
        isFetching: state.loading,
        isPlaceholderData: state.placeholder,
      };
    },
  };
});
import MyWorkPage from "./pages/my-work";
import IssuesPage from "./pages/issues";
import { IssueKanbanBoard } from "./kanban";

const task = (id: string, values: Partial<Issue> = {}): Issue => ({
  id,
  name: id,
  scope: "workspace",
  sequenceId: 1,
  projectIdentifier: "TEAM",
  priority: "Medium",
  status: "Todo",
  assignee: user,
  senderId: "manager",
  wasAssignedToMe: true,
  ...values,
});
const renderPage = (element: ReactNode, entry = "/") =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={createMemoryRouter([{ path: "*", element }], { initialEntries: [entry] })} />
    </QueryClientProvider>
  );
beforeEach(() => {
  state.tableCalls = [];
  state.tableRequests = [];
  state.placeholder = false;
  state.loading = false;
  state.admin = false;
  state.viewAll = false;
  state.viewUnprojected = false;
  state.manageRoles = false;
  state.canCreate = true;
  state.issues = [
    task("received-from-manager", { status: "In Progress" }),
    task("legacy-self-created", { senderId: user.id, status: "In Progress" }),
    task("historical-completed", { status: "Done", createdAt: "2011-01-01" }),
    task("historical-transferred", { assignee: { ...user, id: "next-owner" } }),
  ];
});

describe("member task pages", () => {
  it("keeps the work table mounted while fresh filter results are loading in both scopes", () => {
    state.admin = true;
    state.loading = true;
    for (const element of [<IssuesPage key="all" />, <MyWorkPage key="mine" />]) {
      const html = renderPage(element);
      expect(html).toContain('class="table-card issue-list-card" aria-busy="true"');
      expect(html).toContain("surface-work-table");
      expect(html).toContain("در حال دریافت کارها…");
      expect(html).not.toContain("received-from-manager");
    }
  });
  it("uses configured checkboxes and carries multi-selection to rows, counts and preview in both pages", () => {
    state.admin = true;
    for (const element of [<IssuesPage key="all" />, <MyWorkPage key="mine" />]) {
      state.tableRequests = [];
      const html = renderPage(element, "/?ticket_types=ticket-phone,ticket-administrative");
      expect(html).toContain("نوع تیکت");
      expect(html).toContain('type="checkbox"');
      expect(html).not.toContain("work-group-tabs");
      expect(state.tableRequests).toHaveLength(3);
      for (const request of state.tableRequests)
        expect(request).toMatchObject({ ticketTypes: ["ticket-phone", "ticket-administrative"], workGroup: undefined });
    }
  });
  it("does not silently restore all work after deselecting every ticket type", () => {
    renderPage(<MyWorkPage />, "/?ticket_types=__none__");
    for (const request of state.tableRequests) expect(request.ticketTypes).toEqual([]);
  });
  it("shows ticket subtype labels in both work tables", () => {
    state.admin = true;
    state.issues = [task("telephone", { ticketType: { id: "phone-type", title: "تماس تلفنی" } })];
    for (const element of [<IssuesPage key="all" />, <MyWorkPage key="mine" />]) {
      const html = renderPage(element);
      expect(html).toContain("دسته‌بندی تیکت");
      expect(html).toContain("تماس تلفنی");
    }
  });
  it("opens all personal work for a chart drilldown so a completed slice is not hidden by the default doing tab", () => {
    const filter = JSON.stringify({ field: "ticket_state", op: "eq", value: "done" });
    renderPage(<MyWorkPage />, `/my-work?dashboard_filter=${encodeURIComponent(filter)}`);
    expect(state.tableCalls[0]).toEqual({ view: "mine", tab: "all" });
    expect(state.tableRequests[0]).toMatchObject({ dashboardFilter: filter });
  });
  it("keeps chart conditions on data, counts, previews and CSV table requests", () => {
    state.admin = true;
    const filter = JSON.stringify({ field: "ticket_state", op: "eq", value: "done" });
    const markup = renderPage(<IssuesPage />, `/issues?dashboard_filter=${encodeURIComponent(filter)}&view=saved-view`);
    expect(state.tableRequests).toHaveLength(3);
    for (const request of state.tableRequests)
      expect(request).toMatchObject({ dashboardFilter: filter, dashboardView: "saved-view" });
    expect(markup).toContain("حذف فیلتر نمودار");
  });
  it("loads a saved desk tab before requesting the first table page", () => {
    state.admin = true;
    renderPage(<IssuesPage />, "/sections/home/issues?desk_tab=unreferred&tab=in_progress");
    expect(state.tableCalls[0]).toEqual({ view: "all", tab: "unreferred" });
  });
  it("keeps counters enabled during page changes and only counts the filter preview", () => {
    state.admin = true;
    state.placeholder = true;
    for (const element of [<IssuesPage key="all" />, <MyWorkPage key="mine" />]) {
      state.tableRequests = [];
      renderPage(element);
      expect(state.tableRequests[0].countsOnly).not.toBe(true);
      expect(state.tableRequests[1]).toMatchObject({ countsOnly: true, enabled: true });
      expect(state.tableRequests[2]).toMatchObject({ countsOnly: true, enabled: false });
    }
  });
  it("offers unreferred work in both scopes and maps old customer-waiting links to the combined tab", () => {
    state.admin = true;
    expect(WORK_LIST_TABS.map((item) => item.id)).toEqual([
      "all",
      "in_progress",
      "referred",
      "unreferred",
      "active",
      "overdue",
      "closed",
      "portal",
      "unassigned",
    ]);
    for (const [element, view] of [
      [<IssuesPage key="all" />, "all"],
      [<MyWorkPage key="mine" />, "mine"],
    ] as const) {
      state.tableCalls = [];
      const html = renderPage(element, "/?tab=unreferred");
      expect(html).toContain(view === "mine" ? "تیکت‌های من" : "تیکت‌های ارجاع‌نشده");
      expect(html).toContain("درگاه و منتظر مشتری");
      expect(html).not.toContain("تمام تیکت‌های ارجاع شده");
      expect(state.tableCalls[0]).toEqual({ view, tab: "unreferred" });
      state.tableCalls = [];
      renderPage(element, "/?tab=waiting_customer");
      expect(state.tableCalls[0]).toEqual({ view, tab: "portal" });
    }
  });
  it("restores private tab visibility before requesting the table", () => {
    state.admin = true;
    vi.stubGlobal("localStorage", {
      getItem: (key: string) =>
        key.includes("work-status:") && key.includes(":owner:all") ? JSON.stringify(["in_progress", "closed"]) : null,
    });
    try {
      const html = renderPage(<IssuesPage />);
      expect(html).toContain("نمایش تب‌ها");
      const bar = html.split('<div class="tab-bar">')[1].split("</div>")[0];
      expect(bar).not.toContain("در حال انجام");
      expect(bar).not.toContain("تیکت‌های بسته‌شده");
      expect(html).toContain("historical-completed");
      expect(renderPage(<MyWorkPage />)).toContain("در حال انجام");
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it.each(["all-work", "my-work"])(
    "opens the requested scope's default on %s and preserves explicit tab links",
    (page) => {
      state.admin = true;
      const element = page === "my-work" ? <MyWorkPage /> : <IssuesPage />;
      for (const entry of ["/", "/?tab=unknown"]) {
        state.tableCalls = [];
        const html = renderPage(element, entry);
        expect(state.tableCalls[0]?.tab).toBe("all");
        expect(html).toContain("received-from-manager");
        expect(html).toContain("historical-completed");
      }
      expect(renderPage(element, "/?tab=all")).toContain("historical-completed");
      state.tableCalls = [];
      expect(renderPage(element, "/?tab=in_progress")).not.toContain("historical-completed");
      expect(state.tableCalls[0]?.tab).toBe("in_progress");
    }
  );
  it("shows All Work for the separate unprojected ticket grant", () => {
    state.viewUnprojected = true;
    expect(renderPage(<IssuesPage />)).toContain("کارها");
  });
  it.each([false, true])("opens task detail links in a separate tab for personal=%s", (personal) => {
    state.admin = true;
    const html = renderPage(personal ? <MyWorkPage /> : <IssuesPage />);
    const link = html.match(/<a\b[^>]*href="\/edit\/task\/received-from-manager"[^>]*>/)?.[0];
    expect(link).toBeDefined();
    expect(link).toContain('target="_blank"');
    expect(link).toContain('rel="noopener noreferrer"');
  });
  it("keeps work tabs visible and places customization on the table", () => {
    state.admin = true;
    vi.stubGlobal("localStorage", {
      getItem: (key: string) =>
        key === "crm-table-tabs:issues-admin-status" || key === "crm-table-tabs:ticket"
          ? JSON.stringify(["in_progress", "all", "referred", "__main__"])
          : null,
    });
    try {
      const html = renderPage(<IssuesPage />);
      expect(html).toContain("در حال انجام");
      expect(html).toContain("تیکت‌های ارجاع شده");
      expect(html).not.toContain('aria-label="تب‌های جدول"');
      expect(html).not.toContain("تب‌های من");
      expect(html).toContain("table-tab-picker-trigger");
      expect(html).toContain("تنظیم جدول");
      for (const item of WORK_LIST_TABS) expect(html).toContain(item.label);
      expect(html).not.toContain('aria-label="فیلترهای آماده تیکت"');
      expect(html).toContain('data-grid-virtual="true"');
      expect(html).toContain('aria-colcount="14"');
      expect(html).toContain("مهلت انجام");
      expect(html).toContain("فیلتر");
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("shows all personal work and a task creation action in My Work", () => {
    const html = renderPage(<MyWorkPage />);
    expect(html).toContain("received-from-manager");
    expect(html).toContain("legacy-self-created");
    expect(html).toContain("historical-completed");
    expect(html).toContain("historical-transferred");
    expect(html).not.toContain('aria-label="انتقال به عضو دیگر"');
    expect(html).toContain('aria-label="تغییر وضعیت');
    expect(html).toContain('aria-label="عملیات کار"');
    expect(html).not.toContain("افزودن کار");
    expect(html).toContain("کار جدید");
    expect(html).not.toContain("انتقال به شخص دیگر");
    expect(html).not.toContain("has-inline-transfer");
    expect(html).toContain("personal-work-table");
    expect(html).not.toContain('aria-label="خلاصه کارهای من"');
    expect(html).toContain("جستجوی عنوان، شناسه یا فرستنده");
  });
  it("hides My Work creation when the user lacks Issue.Create", () => {
    state.canCreate = false;
    const html = renderPage(<MyWorkPage />);
    expect(html).not.toContain("تسک / کار جدید");
  });
  it("does not include another person's tasks in the My Work summary or table", () => {
    state.issues = [task("another-persons-task", { assignee: { ...user, id: "other" }, wasAssignedToMe: false })];
    const html = renderPage(<MyWorkPage />);
    expect(html).not.toContain("another-persons-task");
    expect(html).not.toContain("personal-work-row");
    expect(html).toContain("با این فیلترها کاری پیدا نشد");
  });
  it("keeps All Tasks closed to ordinary users and offers complete history in My Work", () => {
    expect(renderPage(<IssuesPage />)).not.toContain('class="issues-page"');
    const html = renderPage(<MyWorkPage />);
    expect(html).toContain("همه");
    expect(html).toContain("بسته‌شده");
  });
  it("shows All Tasks to a member explicitly granted Issue.ViewAll", () => {
    state.viewAll = true;
    expect(renderPage(<IssuesPage />)).toContain("کارها");
  });
  it("shows All Tasks for custom administrative permissions", () => {
    state.viewAll = true;
    state.manageRoles = true;
    expect(renderPage(<IssuesPage />)).toContain("کارها");
  });
  it("keeps task actions in one compact table column", () => {
    state.admin = true;
    const html = renderPage(<IssuesPage />);
    expect(html).toContain('data-column="native:عملیات"');
    expect(html).toContain('class="surface-work-actions"');
    expect(html).toContain('aria-label="عملیات کار"');
    expect(html).not.toContain("has-inline-transfer");
  });
  it("disables dragging and creation on read-only kanban cards", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <IssueKanbanBoard issues={[state.issues[0]]} readOnly onStatusChange={vi.fn()} onCreate={vi.fn()} />
      </MemoryRouter>
    );
    expect(html).toContain('aria-disabled="true"');
    expect(html).toContain('role="region" aria-label="برد کانبان کارها" tabindex="0"');
    expect(html).toContain("--kanban-column-count:");
    expect(html).toContain('data-status="todo"');
    expect(html).toContain('data-status="queued"');
    expect(html).not.toContain("kanban-scroll-controls");
    expect(html).not.toContain('aria-label="افزودن کار به');
    expect(html).not.toContain('role="combobox"');
  });
  it.each([false, true])("shows the four original work board columns for personal=%s", (personal) => {
    state.admin = true;
    state.issues.push(task("in-testing", { statusCode: "testing" }));
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => (key.startsWith("crm:work-filters:v1:") ? '{"view":"board"}' : null),
    });
    try {
      const html = renderPage(personal ? <MyWorkPage /> : <IssuesPage />);
      expect(Array.from(html.matchAll(/data-status="([^"]+)"/g), (match) => match[1])).toEqual([
        "todo",
        "queued",
        "in_progress",
        "done",
      ]);
      expect(html).toContain("received-from-manager");
      expect(html).toContain("historical-completed");
      expect(html).not.toContain("in-testing");
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it.each([false, true])("omits transfer controls from My Work for administrator=%s", (admin) => {
    state.admin = admin;
    const html = renderPage(<MyWorkPage />);
    expect(html).not.toContain('aria-label="انتقال به عضو دیگر"');
    expect(html).not.toContain("has-inline-transfer");
    expect(html).not.toContain("انتقال به شخص دیگر");
    expect(html).not.toContain("افزودن کار");
    expect(html).toContain("کار جدید");
  });
  it.each([false, true])("offers task creation in All Tasks for administrator=%s", (admin) => {
    state.admin = admin;
    if (admin) expect(renderPage(<IssuesPage />)).toContain("کار جدید");
    else expect(renderPage(<IssuesPage />)).not.toContain("کارها");
  });
  it("omits transfer controls on My Work kanban while status dragging and creation remain disabled", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <IssueKanbanBoard
          issues={[state.issues[0]]}
          readOnly
          allowTransfer
          transferMembers={[user, { ...user, id: "recipient", displayName: "Recipient" }]}
          onAssigneeChange={vi.fn()}
          onStatusChange={vi.fn()}
          onCreate={vi.fn()}
        />
      </MemoryRouter>
    );
    expect(html).not.toContain("انتقال به شخص دیگر");
    expect(html).not.toContain("kanban-transfer-control");
    expect(html).not.toContain('role="combobox"');
    expect(html).not.toContain('aria-label="افزودن کار به');
  });
});
