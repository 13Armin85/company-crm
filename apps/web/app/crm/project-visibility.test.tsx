import { renderToStaticMarkup } from "react-dom/server";
import { createMemoryRouter, RouterProvider } from "react-router";
import { describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ status: 403 }));

vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  useProject: () => ({
    data: { id: "revoked", name: "Previously cached project", identifier: "REV", color: "#245ac8" },
    error: { response: { status: state.status } },
    isError: true,
    isLoading: false,
    refetch: vi.fn(),
  }),
  useIssues: () => ({ data: [] }),
  useStates: () => ({ data: [] }),
  useMembers: () => ({ data: [] }),
  useWorkspaceAccess: () => ({ data: { is_admin: false, can: () => true } }),
  useCurrentUser: () => ({ data: { id: "member" } }),
  useCycles: () => ({ data: [] }),
  useActivities: () => ({ data: [] }),
  useUpdateIssueStatus: () => ({ mutate: vi.fn() }),
  useArchiveProject: () => ({ mutate: vi.fn() }),
  useDeleteProject: () => ({ mutate: vi.fn() }),
  useReassignIssue: () => ({ mutate: vi.fn() }),
}));
import ProjectDetailPage from "./pages/project-detail";

describe("project membership visibility", () => {
  const render = () => {
    const router = createMemoryRouter([{ path: "/projects/:id", element: <ProjectDetailPage /> }], {
      initialEntries: ["/projects/revoked"],
    });
    return renderToStaticMarkup(<RouterProvider router={router} />);
  };

  it("hides previously cached project details after access is revoked", () => {
    state.status = 403;
    const html = render();
    expect(html).not.toContain("Previously cached project");
    expect(html).toContain("پروژه پیدا نشد");
  });

  it("offers a retry for a temporary project detail failure", () => {
    state.status = 500;
    const html = render();
    expect(html).toContain("تلاش دوباره");
    expect(html).not.toContain("پروژه پیدا نشد");
    expect(html).toContain("Previously cached project");
  });
});
