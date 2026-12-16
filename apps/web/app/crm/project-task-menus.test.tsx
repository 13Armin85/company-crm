import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Issue, Project } from "./types";

const state = vi.hoisted(() => ({
  permissions: ["Issue.Assign"] as string[],
  userId: "project-owner",
  project: {} as Project,
  tableRequests: [] as {
    enabled: boolean;
    page: number;
    pageSize: number;
    filters: { projectIds: string[] };
    countsOnly?: boolean;
  }[],
}));
vi.mock("./table-hooks", () => ({
  useTasksTable: (options: (typeof state.tableRequests)[number]) => {
    state.tableRequests.push(options);
    return {
      data: {
        rows: [
          {
            id: "task",
            name: "کار تیم",
            scope: "project",
            projectId: "project",
            projectIdentifier: "PRJ",
            sequenceId: 1,
            status: "Todo",
            priority: "Medium",
            assignee: { id: "assignee", displayName: "مسئول فعلی" },
          } as Issue,
        ],
        count: 100,
        page: 1,
        pages: 4,
        tab_counts: { all: 100, closed: 20, in_progress: 30 },
      },
      isLoading: false,
    };
  },
}));
vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  useProject: () => ({ data: state.project, isLoading: false }),
  // Detail pages must not depend on the separately loaded project collection for ownership.
  useProjects: () => ({ data: [] }),
  useStates: () => ({ data: [] }),
  useMembers: () => ({
    data: ["assignee", "recipient"].map((id) => ({
      id,
      displayName: id,
      email: `${id}@example.com`,
      initials: id[0],
      role: "Member",
      avatarColor: "#fff",
    })),
  }),
  useWorkspaceAccess: () => ({ data: { can: (code: string) => state.permissions.includes(code) } }),
  useCurrentUser: () => ({ data: { id: state.userId } }),
  useCycles: () => ({ data: [] }),
  useActivities: () => ({ data: [] }),
  useUpdateIssueStatus: () => ({ mutate: vi.fn(), isPending: false }),
  useReassignIssue: () => ({ mutate: vi.fn(), isPending: false }),
  useDeleteIssue: () => ({ mutate: vi.fn(), isPending: false }),
  useArchiveProject: () => ({ mutate: vi.fn() }),
  useDeleteProject: () => ({ mutate: vi.fn() }),
}));
import ProjectDetailPage from "./pages/project-detail";

const renderTab = (tab: string) => {
  const router = createMemoryRouter([{ path: "/projects/:id", element: <ProjectDetailPage /> }], {
    initialEntries: [`/projects/project?tab=${tab}`],
  });
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
};

beforeEach(() => {
  state.tableRequests = [];
  state.permissions = ["Issue.Assign"];
  state.userId = "project-owner";
  state.project = { id: "project", name: "پروژه", identifier: "PRJ", createdById: "project-owner" };
});

describe("project work loading", () => {
  it("loads one bounded project page instead of every issue in the workspace", () => {
    renderTab("issues");
    expect(state.tableRequests.filter((request) => request.enabled)).toEqual([
      expect.objectContaining({ page: 1, pageSize: 25, filters: expect.objectContaining({ projectIds: ["project"] }) }),
    ]);
  });
  it("does not load work tables when viewing project members", () => {
    renderTab("members");
    expect(state.tableRequests.every((request) => !request.enabled)).toBe(true);
  });
});

describe.each(["overview", "issues", "board"])("project task menu in %s", (tab) => {
  it.each(["createdById", "projectLeadId"])("keeps operations and removes direct assignment for %s", (field) => {
    state.project = { id: "project", name: "پروژه", identifier: "PRJ", [field]: "project-owner" };
    const html = renderTab(tab);
    expect(html).toContain('aria-label="عملیات کار"');
    expect(html).not.toContain("kanban-transfer-control");
    expect(html).not.toContain("مسئول جدید");
    expect(html).not.toContain("حذف کار");
  });
  it("keeps details available without an assignment grant", () => {
    state.userId = "unrelated";
    state.permissions = [];
    expect(renderTab(tab)).toContain('aria-label="عملیات کار"');
    expect(renderTab(tab)).not.toContain("kanban-transfer-control");
  });
});
