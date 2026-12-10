import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { TeamFilterPills } from "./dashboard/team";
import { ProjectResponsibles } from "./pages/project-responsibles";
import { DeskSidebarLinks, PinToDeskButton } from "./desk-shortcuts";
import { useUIStore } from "./store";
import { canBrowseAllWork } from "./access/permission-map";

vi.mock("./store", () => {
  const state = { workspaceSlug: "desk-test", toast: vi.fn() };
  return {
    useUIStore: Object.assign((selector: (value: typeof state) => unknown) => selector(state), {
      getState: () => state,
      setState: vi.fn(),
    }),
  };
});

function render(children: ReactNode, seed: { key: unknown[]; data: unknown }[] = []) {
  useUIStore.setState({ workspaceSlug: "desk-test" });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  for (const row of seed) client.setQueryData(row.key, row.data);
  return renderToStaticMarkup(
    <MemoryRouter>
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    </MemoryRouter>
  );
}

describe("project responsibility and desk controls", () => {
  it("uses accessible pill buttons and retains complete filter titles", () => {
    const title = "پروژه با عنوان طولانی برای نمایش کامل";
    const html = render(
      <TeamFilterPills
        label="پروژه‌ها"
        all="همه پروژه‌ها"
        value="one"
        options={[{ id: "one", name: title }]}
        onChange={() => {}}
      />
    );
    expect(html).toContain(title);
    expect(html).toContain('aria-pressed="true"');
    expect(html.match(/<button/g)).toHaveLength(2);
    expect(html).not.toContain("<select");
    expect(html).toContain('role="group"');
  });
  it("shows the responsibility editor only when authorized by the server", () => {
    const data = { responsible_ids: ["u1"], options: [{ id: "u1", name: "مسئول اول" }], can_manage: false };
    const seed = (can_manage: boolean) => [
      { key: ["project-responsibles", "desk-test", "p1"], data: { ...data, can_manage } },
    ];
    const readonly = render(<ProjectResponsibles projectId="p1" />, seed(false));
    expect(readonly).toContain("مسئول اول");
    expect(readonly).not.toContain("ذخیرهٔ مسئولان");
    const editable = render(<ProjectResponsibles projectId="p1" />, seed(true));
    expect(editable).toContain("ذخیرهٔ مسئولان");
    expect(editable).toContain("مسئول اول");
    expect(editable).toContain("ابتدا فرد را به اعضای پروژه اضافه کنید");
    expect(readonly).not.toContain("ابتدا فرد را به اعضای پروژه اضافه کنید");
  });
  it("renders only server-loaded shortcuts with their original route and full tab target", () => {
    const to = "/sections/work/projects/p1?desk_tab=members";
    const html = render(<DeskSidebarLinks onNavigate={() => {}} />, [
      { key: ["desk-shortcuts", "desk-test"], data: { items: [{ to, title: "<script>unsafe</script>" }] } },
    ]);
    expect(html).toContain('href="/sections/home/projects/p1?desk_tab=members"');
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script>");
    expect(html).toContain("برداشتن از میز کار");
    expect(html).not.toContain("دسترسی سریع");
    expect(render(<DeskSidebarLinks onNavigate={() => {}} />)).toBe("");
    expect(render(<PinToDeskButton />)).toContain('aria-label="افزودن به میز کار"');
  });
  it("allows the work page through a scoped responsibility grant without global view-all", () => {
    expect(canBrowseAllWork((code) => code === "Issue.ViewManagedProjects")).toBe(true);
    expect(canBrowseAllWork(() => false)).toBe(false);
  });
});
