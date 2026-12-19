import type { ReactNode } from "react";
import { Menu, MenuItems } from "@headlessui/react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  permissions: [] as string[],
  authenticated: false,
  loading: false,
  systemRole: false,
  projects: vi.fn(),
}));
vi.mock("../api", () => ({
  useWorkspaceAccess: () => ({ data: { can: (code: string) => state.permissions.includes(code) }, isLoading: false }),
  useOrganizationRoles: () => ({
    data: [
      {
        id: "support",
        name: "پشتیبانی",
        description: "نقش سازمانی",
        isActive: false,
        permissionIds: [],
        userCount: 3,
        systemKey: state.systemRole ? "team_manager" : undefined,
      },
    ],
    isLoading: false,
  }),
  useOrganizationRole: () => ({ data: { id: "support", name: "پشتیبانی", permissionIds: ["permission", "legacy"] } }),
  useOrganizationPermissions: () => ({
    data: [
      {
        id: "permission",
        code: "User.View",
        name: "مشاهده کاربران",
        description: "فهرست اعضا",
        category: "User",
        isActive: true,
      },
    ],
  }),
  useSaveOrganizationRole: () => ({ isPending: false }),
  useDeactivateOrganizationRole: () => ({ isPending: false }),
  useDeleteOrganizationObject: () => ({ isPending: false }),
  useOrganizationUnits: () => ({
    data: [{ id: "sales-unit", title: "واحد فروش", memberIds: [], isActive: true }],
    isLoading: false,
  }),
  useSaveOrganizationUnit: () => ({ isPending: false }),
  useDeactivateOrganizationUnit: () => ({ isPending: false }),
  useCreateWorkspaceUser: () => ({ isPending: false }),
  useMembers: () => ({
    data: [
      {
        id: "user",
        displayName: "کاربر آزمایشی",
        email: "user@example.com",
        initials: "ک",
        avatarColor: "#000",
        isActive: false,
        roles: [
          { id: "support", name: "پشتیبانی" },
          { id: "sales", name: "فروش" },
        ],
      },
    ],
    isLoading: false,
  }),
  useCurrentUser: () => ({
    data: state.authenticated ? { id: "user" } : undefined,
    isLoading: state.loading,
    error: undefined,
    refetch: vi.fn(),
  }),
  useProjects: state.projects,
  useNotifications: vi.fn(),
  useWorkspaces: vi.fn(),
  useAppearance: vi.fn(),
  useSelectWorkspace: vi.fn(),
  useUpdateAppearance: vi.fn(),
  clearClientSession: vi.fn(),
  api: { interceptors: { response: { use: vi.fn(), eject: vi.fn() } } },
}));
vi.mock("./api", () => ({
  useAbsences: () => ({
    data: {
      absences: [
        {
          id: "hidden-absence-id",
          user: "hidden-user-id",
          user_name: "کاربر آزمایشی",
          starts_at: "2026-10-18T06:00:00Z",
          ends_at: "2026-10-18T14:00:00Z",
          reason: "مرخصی",
          current_status: "active",
          can_edit: true,
          can_end: true,
        },
      ],
      manageable_user_ids: [],
    },
    isLoading: false,
  }),
  useAccessMutation: () => ({ isPending: false }),
  useUserAccess: () => ({
    data: {
      explanations: [
        { code: "User.View", name: "مشاهده کاربران", source: "user_deny", granted: false, has_conflict: true },
      ],
    },
  }),
  useUserExceptions: () => ({
    data: [
      {
        id: "exception",
        permission: "permission",
        permission_code: "User.View",
        effect: "DENY",
        starts_at: null,
        ends_at: null,
        is_active: true,
      },
    ],
  }),
}));
const tablePage = vi.hoisted(() => ({
  page: <T,>(rows: T[], extra = {}) => ({
    data: { rows, count: rows.length, page: 1, pages: 1, page_size: 25, ...extra },
    isLoading: false,
    isFetching: false,
  }),
}));
vi.mock("../table-hooks", async () => {
  const api = await import("../api");
  const access = await import("./api");
  const { page } = tablePage;
  return {
    useRolesTable: () => page(api.useOrganizationRoles().data ?? []),
    useMembersTable: () => page(api.useMembers().data ?? []),
    useAbsencesTable: () => {
      const data = access.useAbsences(true).data;
      return page(data?.absences ?? [], { manageable_user_ids: data?.manageable_user_ids ?? [] });
    },
    useUserExceptionsTable: () => page(access.useUserExceptions("user", true).data ?? []),
  };
});
vi.mock("../components", () => ({
  PageHeader: ({ title, actions }: { title: string; actions?: ReactNode }) => (
    <header>
      {title}
      {actions}
    </header>
  ),
  Button: ({ children }: { children?: ReactNode }) => <button>{children}</button>,
  SearchBox: ({ placeholder }: { placeholder?: string }) => <input type="search" placeholder={placeholder} />,
  Skeleton: () => <span>Loading</span>,
  Avatar: () => <span>Avatar</span>,
  EmptyState: () => <span>Empty</span>,
  Breadcrumb: () => null,
  CommandPalette: () => null,
  CreateModal: () => null,
  IconButton: () => null,
  NotificationDrawer: () => null,
  ToastRegion: () => null,
}));

import RolesPage, { RoleActionItems } from "../pages/roles";
import AbsencesPage from "../pages/absences";
import RolePermissionsPage from "../pages/role-permissions";
import OrganizationPage from "../pages/organization";
import { UserAccessPanel } from "./user-access";
import TeamPage, { UserActionItems } from "../pages/team";
import type { Member } from "../types";
import { AuthenticationBoundary } from "../layout";

const renderPage = (children: ReactNode) => {
  const router = createMemoryRouter([{ id: "test", path: "*", element: children }]);
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
};

const renderRoleActions = () =>
  renderPage(
    <Menu>
      <MenuItems static>
        <RoleActionItems
          role={{
            id: "support",
            name: "پشتیبانی",
            description: "",
            isActive: false,
            permissionIds: [],
            systemKey: state.systemRole ? "team_manager" : undefined,
          }}
          can={(code) => state.permissions.includes(code)}
          busy={false}
          onEdit={vi.fn()}
          onToggle={vi.fn()}
          onDelete={vi.fn()}
        />
      </MenuItems>
    </Menu>
  );

describe("CRM access pages", () => {
  beforeEach(() => {
    state.permissions = [];
    state.authenticated = false;
    state.loading = false;
    state.systemRole = false;
    state.projects.mockClear();
  });

  it("keeps the technical catalog read only and hides role mutation controls", () => {
    state.permissions = ["Role.View", "Permission.View"];
    const html = renderPage(<RolesPage />) + renderRoleActions();
    expect(html).toContain("مشاهده مجوزها");
    expect(html).not.toContain("User.View");
    expect(html).not.toContain("کاتالوگ");
    expect(html).not.toContain("نقش جدید");
    expect(html).not.toContain("غیرفعال کردن");
    expect(html).not.toContain('type="number"');
    expect(html).not.toContain("identifier-badge");
    expect(html).not.toContain("شناسه نقش");
    expect(html).toContain('href="/roles/support/permissions"');
  });

  it("separates the system role notice from its name and keeps system roles protected", () => {
    state.permissions = ["Role.View", "Role.Delete"];
    state.systemRole = true;
    const html = renderPage(<RolesPage />) + renderRoleActions();
    expect(html).toMatch(/<a[^>]*href="\/roles\/support\/permissions"[^>]*>پشتیبانی<\/a>/);
    expect(html).toContain('<small class="role-system-badge">نقش سیستمی</small>');
    expect(html).not.toContain("حذف نقش");
    state.systemRole = false;
    const customRole = renderPage(<RolesPage />) + renderRoleActions();
    expect(customRole).not.toContain("نقش سیستمی");
    expect(customRole).toContain("حذف نقش");
  });

  it("shows absence details and actions without displaying record identifiers", () => {
    state.permissions = ["Absence.View"];
    const html = renderPage(<AbsencesPage />);
    expect(html).toContain("کاربر آزمایشی");
    expect(html).toContain("مرخصی");
    expect(html).toContain("ویرایش");
    expect(html).toContain("پایان عدم حضور");
    expect(html).toContain("جستجوی نام کاربر یا علت عدم حضور…");
    expect(html).not.toContain("identifier-badge");
    // Row tracking attributes may contain IDs; the displayed cells must not.
    const cells = (html.match(/<tbody[^>]*>([\s\S]*?)<\/tbody>/)?.[1] || "").replace(/<[^>]*>/g, "");
    expect(cells).toContain("کاربر آزمایشی");
    expect(cells).not.toContain("hidden-absence-id");
    expect(cells).not.toContain("hidden-user-id");
    expect(cells).not.toContain("شناسه");
  });

  it("renders an accessible icon for delegates in the organization tree", () => {
    state.permissions = ["OrganizationUnit.View"];
    const html = renderPage(<OrganizationPage />);
    const button = html.match(/<button[^>]*aria-label="جانشینان واحد فروش"[^>]*>[\s\S]*?<\/button>/)?.[0];
    expect(button).toBeDefined();
    expect(button).toContain("<svg");
    expect(button).toContain('aria-expanded="false"');
    expect(button).not.toContain(">جانشینان<");
    expect(html).not.toContain("identifier-badge");
    expect(html).not.toContain("شناسه واحد");
  });

  it.each([
    ["OrganizationUnit.Disable", "غیرفعال کردن"],
    ["OrganizationUnit.Delete", "حذف واحد"],
  ])("renders an icon with a Persian accessible name for %s", (permission, label) => {
    state.permissions = ["OrganizationUnit.View", permission];
    const html = renderPage(<OrganizationPage />);
    const button = html.match(new RegExp(`<button[^>]*aria-label="${label}"[^>]*>[\\s\\S]*?<\\/button>`))?.[0];
    expect(button).toBeDefined();
    expect(button).toContain("<svg");
    expect(button).toContain(`title="${label}"`);
    expect(button).not.toContain(`>${label}<`);
    expect(html).not.toContain(`aria-label="${label === "حذف واحد" ? "غیرفعال کردن" : "حذف واحد"}"`);
  });

  it("shows multiple custom role chips and inactive membership status", () => {
    state.permissions = ["User.View"];
    const html = renderPage(<TeamPage />);
    expect(html).toContain("پشتیبانی");
    expect(html).toContain("فروش");
    expect(html).toContain("غیرفعال");
    expect(html).not.toContain('type="password"');
    expect(html).not.toContain("ساخت کاربر جدید");
    expect(html).not.toContain("identifier-badge");
    expect(html).not.toContain("شناسه کاربر");
    expect(html).toContain('href="/team/user"');
  });

  it("allows unit manager editing independently of structure editing", () => {
    state.permissions = ["OrganizationUnit.View", "OrganizationUnit.Manager.Assign"];
    const html = renderPage(<OrganizationPage />);
    expect(html).toContain('title="ویرایش"');
    expect(html).not.toContain("واحد جدید");
    expect(html).not.toContain("غیرفعال کردن");
    expect(html).not.toContain("حذف واحد");
  });

  it("keeps the separate role permission page read only with Role.View", () => {
    state.permissions = ["Role.View"];
    const html = renderPage(<RolePermissionsPage />);
    expect(html).toContain("مشاهده کاربران");
    expect(html).toContain("مجوز قدیمی یا غیرفعال");
    expect(html).toMatch(/<fieldset[^>]*disabled=""/);
    expect(html).not.toContain("ذخیره مجوزها");
  });

  it("allows role permission assignment without role identity editing or Role.View", () => {
    state.permissions = ["Role.Permission.Assign"];
    const html = renderPage(<RolePermissionsPage />);
    expect(html).toContain("ذخیره مجوزها");
    expect(html).not.toMatch(/<fieldset[^>]*disabled=""/);
  });

  it("shows scoped role membership counts and independent role/catalog searches", () => {
    state.permissions = ["Role.View", "Permission.View"];
    const html = renderPage(<RolesPage />) + renderRoleActions();
    expect(html).toContain("کاربران دارای نقش");
    expect(html).toContain("۳");
    expect(html.match(/type="search"/g)).toHaveLength(1);
    expect(html).toContain("مشاهده مجوزها");
  });

  it("explains deny conflicts and exposes exception editing only to authorized managers", () => {
    state.permissions = ["Access.UserException.View", "Access.EffectivePermission.View"];
    const readonly = renderPage(<UserAccessPanel userId="user" />);
    expect(readonly).toContain("تعارض اجازه و منع؛ منع اولویت دارد.");
    expect(readonly).not.toContain("ویرایش دسترسی");
    state.permissions.push("Access.UserException.Manage");
    expect(renderPage(<UserAccessPanel userId="user" />)).toContain("ویرایش دسترسی");
  });

  it("allows editing role grants independently of editing role identity", () => {
    state.permissions = ["Role.View", "Role.Permission.Assign", "Permission.View"];
    const html = renderPage(<RolesPage />) + renderRoleActions();
    expect(html).toContain("مدیریت مجوزها");
    expect(html).not.toContain("غیرفعال کردن");
    expect(html).not.toContain("نقش جدید");
  });

  it("shows each user action only with its own permission", () => {
    const member = { id: "user", displayName: "کاربر" } as Member;
    const actions = () =>
      renderPage(
        <Menu as="div">
          <UserActionItems
            member={member}
            can={(code) => state.permissions.includes(code)}
            onChangePassword={vi.fn()}
            onRemove={vi.fn()}
          />
        </Menu>
      );
    state.permissions = ["User.ChangePassword"];
    expect(actions()).toContain("تغییر رمز عبور");
    expect(actions()).not.toContain("حذف کاربر");
    expect(actions()).not.toContain("تغییر اطلاعات هویتی");
    state.permissions = ["User.Edit", "User.Delete"];
    expect(actions()).toContain("تغییر اطلاعات هویتی");
    expect(actions()).toContain("حذف کاربر");
    expect(actions()).not.toContain("تغییر رمز عبور");
    state.permissions = ["User.Role.Assign"];
    expect(actions()).toContain("تغییر اطلاعات هویتی");
    expect(actions()).not.toContain("تغییر رمز عبور");
    expect(actions()).not.toContain("حذف کاربر");
  });

  it("never mounts the private shell or its queries for a logged out user", () => {
    const html = renderPage(<AuthenticationBoundary />);
    expect(html).not.toContain("page-content");
    expect(state.projects).not.toHaveBeenCalled();
  });

  it("waits for session verification even when a user is cached", () => {
    state.authenticated = true;
    const html = renderPage(<AuthenticationBoundary />);
    expect(html).not.toContain("در حال بررسی حساب");
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-label="در حال بارگذاری"');
    expect(html).toContain('aria-busy="true"');
    expect(html).toContain("account-loading.gif");
    expect(html).toContain('media="(prefers-reduced-motion: reduce)"');
    expect(html).not.toContain("page-content");
    expect(state.projects).not.toHaveBeenCalled();
  });
});
