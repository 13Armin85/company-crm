import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import EngineSettingsPage from "./settings-page";
import { ProfileSettings } from "../pages/settings";
import { useUIStore } from "../store";

const state = vi.hoisted(() => ({ avatar: "", removing: false, uploading: false }));
vi.mock("../api", async () => ({
  ...(await vi.importActual<typeof import("../api")>("../api")),
  useWorkspaceAccess: () => ({ data: { can: () => true } }),
  useCurrentUser: () => ({
    data: { id: "me", displayName: "کاربر", initials: "ک", email: "me@example.com", avatarUrl: state.avatar },
  }),
  useUploadAvatar: () => ({ isPending: state.uploading, mutate: vi.fn() }),
  useRemoveAvatar: () => ({ isPending: state.removing, mutate: vi.fn() }),
  useUpdateUserProfile: () => ({ isPending: false, mutate: vi.fn() }),
  useSignOut: () => ({ isPending: false, mutate: vi.fn() }),
}));

function renderPage(children: React.ReactNode) {
  const client = new QueryClient();
  useUIStore.setState({ workspaceSlug: "" });
  client.setQueryData(["crm-navigation", undefined], {
    categories: [
      { id: "work", title: "کارها" },
      { id: "settings", title: "تنظیمات" },
    ],
    design_pages: [
      { code: "ticket", title: "کارها", category: "work" },
      { code: "profile", title: "پروفایل من", category: "settings" },
    ],
    design_tabs: [],
    preferences: { design_sidebar: null },
    all_design_title: "همه دسته‌ها",
  });
  client.setQueryData(["entity-engine", "", "surfaces", "surfaces/"], {
    results: [
      { code: "ticket", title: "کارها", native_columns: ["عنوان"] },
      { code: "profile", title: "پروفایل من", native_columns: [] },
    ],
  });
  client.setQueryData(["entity-engine", "", "catalog", "catalog/"], {
    entities: [{ id: "work", code: "ticket", title: "کار", adapter: "ticket", is_active: true, parent: null }],
  });
  client.setQueryData(["entity-engine", "", "fields", "definitions/fields/"], []);
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <RouterProvider router={createMemoryRouter([{ path: "*", element: children }])} />
    </QueryClientProvider>
  );
  client.clear();
  return html;
}

describe("simplified forms and profile", () => {
  beforeEach(() => {
    state.avatar = "";
    state.removing = false;
    state.uploading = false;
  });
  it("offers both entity forms and native page forms in the same designer", () => {
    const html = renderPage(<EngineSettingsPage />);
    expect(html).toContain("کارها");
    expect(html).toContain("پروفایل من");
    expect(html).toContain("فرم و جدول کدام بخش را تنظیم می‌کنید؟");
    expect(html).toContain("جستجوی بخش");
    expect(html).not.toContain("بخش‌های طراحی");
    expect(html).toContain('type="search"');
    expect(html).toContain("جستجوی بخش");
    expect(html).not.toContain("موجودیت جدید");
    expect(html).not.toContain("engine-workspace-primary");
    for (const label of [
      "نقش‌های سازمانی",
      "کتابخانه فیلدها",
      "قالب و انتقال تنظیمات",
      "ممیزی تعاریف",
      "مشاهده رکوردها",
      'href="/entities',
    ])
      expect(html).not.toContain(label);
  });
  it("offers avatar removal only when the current user has a picture", () => {
    expect(renderPage(<ProfileSettings />)).not.toContain("حذف تصویر پروفایل");
    state.avatar = "/avatar.png";
    expect(renderPage(<ProfileSettings />)).toContain("حذف تصویر پروفایل");
  });
  it("uses accessible photo buttons with a hidden native file picker", () => {
    const html = renderPage(<ProfileSettings />);
    expect(html).toContain('class="profile-avatar-preview"');
    expect(html).toContain('aria-label="تغییر تصویر پروفایل"');
    expect(html).toContain('aria-label="بارگذاری تصویر پروفایل"');
    expect(html).toContain("aria-controls=");
    expect(html).toContain('type="file"');
    expect(html).toContain('hidden=""');
    expect(html).toContain("انتخاب تصویر پروفایل");
  });
  it("exposes upload progress and prevents concurrent photo actions", () => {
    state.uploading = true;
    const html = renderPage(<ProfileSettings />);
    expect(html).toContain('aria-busy="true"');
    expect(html).toContain('role="status"');
    expect(html).toContain("در حال بارگذاری");
    expect(html).toContain('disabled=""');
  });
  it("prevents simultaneous removal and upload", () => {
    state.avatar = "/avatar.png";
    state.removing = true;
    const html = renderPage(<ProfileSettings />);
    expect(html).toContain("در حال حذف…");
    expect(html).toMatch(/type="file"[^>]*disabled/);
  });
});
