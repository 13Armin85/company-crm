import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Routes, Route } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { NavigationContext, CategorizedOutlet } from "./navigation";
import type { NavigationDocument } from "./navigation-paths";
import { ShellNavigation } from "./app-shell";
import { deskShortcutHref, isDeskShortcutActive, isDeskShortcutPath, selectedDeskTab } from "./desk-shortcut-paths";

vi.mock("./engine/sidebar-pages", () => ({ SidebarPages: () => null }));
vi.mock("./store", () => {
  const state = { workspaceSlug: "desk-test", toast: vi.fn() };
  return {
    useUIStore: Object.assign((selector: (value: typeof state) => unknown) => selector(state), {
      getState: () => state,
    }),
  };
});

const source = {
  code: "projects",
  path: "/projects",
  to: "/sections/work/projects",
  label: "پروژه‌ها",
  icon: "FolderKanban",
  end: false,
};
const home = { code: "dashboard", path: "/", to: "/sections/home", label: "داشبورد", icon: "Home", end: true };
const document: NavigationDocument = {
  categories: [
    { id: "home", label: "میز کار", title: "میز کار من", icon: "Home", to: "/sections/home", items: [home] },
    { id: "work", label: "کارها", title: "کارها", icon: "FolderKanban", to: "/sections/work", items: [source] },
  ],
  routes: [
    { ...home, category: "home" },
    { ...source, category: "work" },
  ],
  entities: [],
  design_pages: [],
  design_tabs: [],
  all_design_title: "",
  preferences: { design_sidebar: null },
};
const item = { to: "/sections/work/projects/p1?desk_tab=members", title: "اعضای پروژه" };
function render(children: ReactNode, path: string, items = [item], pending = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  if (!pending) client.setQueryData(["desk-shortcuts", "desk-test"], { items });
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
      <QueryClientProvider client={client}>
        <NavigationContext.Provider value={document}>{children}</NavigationContext.Provider>
      </QueryClientProvider>
    </MemoryRouter>
  );
}
const shell = (
  <ShellNavigation
    can={() => true}
    collapsed={false}
    mobileOpen={false}
    unreadCount={0}
    projects={[]}
    canCreateProject={false}
    canCreatePage={false}
    onCreateProject={() => {}}
    onToggleCollapsed={() => {}}
    onOpenMobile={() => {}}
    onCloseMobile={() => {}}
  />
);
describe("desk sidebar copies", () => {
  it("loads the saved project/work tab immediately instead of resetting to the page default", () => {
    expect(selectedDeskTab(new URLSearchParams("desk_tab=members&tab=overview"), "overview")).toBe("members");
    expect(selectedDeskTab(new URLSearchParams("desk_tab=closed"), "in_progress")).toBe("closed");
    expect(selectedDeskTab(new URLSearchParams("tab=issues"), "overview")).toBe("issues");
    expect(selectedDeskTab(new URLSearchParams(), "in_progress")).toBe("in_progress");
  });
  it("puts saved tabs directly in the desk sidebar and preserves the original section", () => {
    const desk = render(shell, "/sections/home/projects/p1?desk_tab=members");
    expect(desk).toContain('href="/sections/home/projects/p1?desk_tab=members"');
    expect(desk).toContain("اعضای پروژه");
    expect(desk).toContain('class="shell-link active"');
    expect(desk).not.toContain("دسترسی سریع");
    expect(desk).toContain("برداشتن از میز کار");
    const original = render(shell, "/sections/work/projects");
    expect(original).toContain('href="/sections/work/projects"');
    expect(original).not.toContain('class="desk-sidebar-item"');
    expect(document.categories[1].items).toEqual([source]);
  });
  it("opens the original page content in the desk location without redirecting it away", () => {
    const page = (
      <Routes>
        <Route element={<CategorizedOutlet />}>
          <Route path="/sections/home/projects/:id" element={<h1>Project content</h1>} />
        </Route>
      </Routes>
    );
    expect(render(page, "/sections/home/projects/p1?desk_tab=members")).toContain("Project content");
    expect(render(page, "/sections/home/projects/p1", [], true)).toContain("در حال دریافت تب‌های میز کار");
    expect(render(page, "/sections/home/projects/p1", [])).not.toContain("Project content");
  });
  it("retains the selected tab, filters and anchor in the copy", () => {
    expect(deskShortcutHref("/sections/work/projects/p1?desk_tab=members&query=x#details")).toBe(
      "/sections/home/projects/p1?desk_tab=members&query=x#details"
    );
    expect(deskShortcutHref("/entities/subsystems")).toBe("/sections/home/entities/subsystems");
    expect(isDeskShortcutActive(item, "/sections/home/projects/p1?desk_tab=members")).toBe(true);
    expect(isDeskShortcutActive(item, "/sections/home/projects/p1?desk_tab=issues")).toBe(false);
    expect(isDeskShortcutPath([item], "/sections/home/projects/p2")).toBe(false);
    expect(isDeskShortcutPath([item], "/sections/work/projects/p1")).toBe(false);
  });
});
