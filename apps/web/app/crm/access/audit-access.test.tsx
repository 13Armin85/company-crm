import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AccessAuditPanel } from "./audit";

const state = vi.hoisted(() => ({
  admin: false,
  loading: false,
  error: null as { response: { status: number } } | null,
  query: vi.fn(),
}));
vi.mock("../api", () => ({
  api: { get: vi.fn() },
  errorMessage: () => "Failed",
  useCurrentUser: () => ({ data: { timeZone: "Asia/Tehran" } }),
  useWorkspaceAccess: () => ({ data: { is_admin: state.admin, can: () => true }, isLoading: state.loading }),
}));
vi.mock("../store", () => ({
  useUIStore: (selector: (value: { workspaceSlug: string }) => unknown) => selector({ workspaceSlug: "audit-test" }),
}));
vi.mock("../error-state", () => ({
  ErrorNotice: ({ message }: { message?: string | null | false }) => <p>{message}</p>,
}));
vi.mock("@tanstack/react-query", () => ({
  useQuery: (options: unknown) => {
    state.query(options);
    return {
      isLoading: false,
      isFetching: false,
      error: state.error,
      data: {
        results: [
          {
            id: "private",
            title: "Private audit event",
            actor: { name: "Admin" },
            subject: { name: "Role" },
            created_at: "2026-12-10T10:00:00Z",
          },
        ],
        actions: {},
      },
    };
  },
}));

describe("administrator-only live audit", () => {
  beforeEach(() => {
    state.admin = false;
    state.loading = false;
    state.error = null;
    state.query.mockClear();
  });
  it("rejects a nonadmin even with permission and cached audit events", () => {
    const html = renderToStaticMarkup(<AccessAuditPanel />);
    expect(html).toContain("فقط برای ادمین سامانه");
    expect(html).not.toContain("Private audit event");
    expect(state.query.mock.lastCall?.[0].enabled).toBe(false);
  });
  it("shows admins the live stream and polls every three seconds", () => {
    state.admin = true;
    const html = renderToStaticMarkup(<AccessAuditPanel />);
    expect(html).toContain("Private audit event");
    expect(html).toContain("نمایش زنده");
    const options = state.query.mock.lastCall?.[0];
    expect(options.enabled).toBe(true);
    expect(options.refetchInterval({ state: { error: null } })).toBe(3000);
    expect(options.refetchInterval({ state: { error: { response: { status: 403 } } } })).toBe(false);
  });
  it("hides cached data as soon as the server revokes access", () => {
    state.admin = true;
    state.error = { response: { status: 403 } };
    expect(renderToStaticMarkup(<AccessAuditPanel />)).not.toContain("Private audit event");
  });
});
