import { renderToStaticMarkup } from "react-dom/server";
import { createMemoryRouter, MemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  workflowError: false,
  extensionError: false,
  workflowAccess: true,
  extensionAccess: true,
  workflowEnabled: true,
  canViewErrors: false,
  errorListRequested: false,
}));

vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  errorMessage: (_error: unknown, fallback: string) => fallback,
  useWorkspaceAccess: () => ({
    data: {
      can: (code: string) =>
        (code === "Workflow.View" && state.workflowAccess) ||
        code === "Workflow.ViewAll" ||
        (code === "Ticket.Extension.Review" && state.extensionAccess),
    },
  }),
}));
vi.mock("../components", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../components")>()),
  PageHeader: ({ title }: { title: string }) => title,
}));
vi.mock("../api/workflow", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/workflow")>()),
  useWorkflowInbox: (enabled = true) => {
    state.workflowEnabled = enabled;
    return {
      data: { steps: [], extensions: [], can_view_errors: state.canViewErrors },
      isLoading: false,
      isError: state.workflowError,
      error: new Error("network"),
      refetch: vi.fn(),
    };
  },
  useWorkflowInstances: () => {
    state.errorListRequested = true;
    return {
      data: [
        {
          id: "error-1",
          entity: "ticket",
          record_id: "ticket-1",
          record_title: "تیکت آزمایشی",
          definition: "مسیر",
          current_step: "بررسی",
          error_message: "مسئول را بررسی کنید",
        },
      ],
      isError: false,
    };
  },
}));
vi.mock("../api/ticket", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/ticket")>()),
  useTicketExtensionInbox: () => ({
    data: [],
    isLoading: false,
    isError: state.extensionError,
    error: new Error("network"),
    refetch: vi.fn(),
  }),
}));

import WorkflowInboxPage from "./inbox-page";
import { TicketExtensionInbox } from "../ticket/extension-inbox";

beforeEach(() => {
  state.workflowError = false;
  state.extensionError = false;
  state.workflowAccess = true;
  state.extensionAccess = true;
  state.canViewErrors = false;
  state.errorListRequested = false;
});

describe("items awaiting my action", () => {
  it("never requests or renders errors for a normal user even with ViewAll", () => {
    const html = renderToStaticMarkup(
      <RouterProvider router={createMemoryRouter([{ path: "/", element: <WorkflowInboxPage /> }])} />
    );
    expect(state.errorListRequested).toBe(false);
    expect(html).not.toContain('aria-label="فرایندهای دارای خطا"');
  });
  it("shows error processes only when the server confirms the organizational manager/admin policy", () => {
    state.canViewErrors = true;
    const html = renderToStaticMarkup(
      <RouterProvider router={createMemoryRouter([{ path: "/", element: <WorkflowInboxPage /> }])} />
    );
    expect(state.errorListRequested).toBe(true);
    expect(html).toContain('aria-label="فرایندهای دارای خطا"');
  });
  it("hides extension details when the review permission is absent", () => {
    state.extensionAccess = false;
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <TicketExtensionInbox />
      </MemoryRouter>
    );
    expect(html).toBe("");
  });
  it("keeps ticket actions visible and skips workflow fetching for a personal reviewer", () => {
    state.workflowAccess = false;
    state.workflowError = true;
    const html = renderToStaticMarkup(
      <RouterProvider router={createMemoryRouter([{ path: "/", element: <WorkflowInboxPage /> }])} />
    );
    expect(state.workflowEnabled).toBe(false);
    expect(html).toContain("درخواست تمدیدی منتظر بررسی شما نیست");
    expect(html).not.toContain('class="error-state"');
  });
  it("shows the empty state only when the workflow inbox loaded successfully", () => {
    const html = renderToStaticMarkup(
      <RouterProvider router={createMemoryRouter([{ path: "/", element: <WorkflowInboxPage /> }])} />
    );
    expect(html).toContain("موردی منتظر شما نیست");
  });

  it("shows a retry action when the workflow inbox fails", () => {
    state.workflowError = true;
    const html = renderToStaticMarkup(
      <RouterProvider router={createMemoryRouter([{ path: "/", element: <WorkflowInboxPage /> }])} />
    );
    expect(html).toContain('class="error-state"');
    expect(html).toContain("تلاش دوباره");
    expect(html).not.toContain("موردی منتظر شما نیست");
  });

  it("shows a retry action when ticket extensions fail to load", () => {
    state.extensionError = true;
    const html = renderToStaticMarkup(
      <MemoryRouter>
        <TicketExtensionInbox />
      </MemoryRouter>
    );
    expect(html).toContain('class="error-state"');
    expect(html).toContain("تلاش دوباره");
  });
});
