import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { availableDesignTab, designCapabilities } from "./design-capabilities";
import type { EntityDefinition } from "./api";
import type { SurfaceSchema } from "./surface";
import { DesignWorkspace } from "./design-workspace";

const state = vi.hoisted(() => ({
  entities: [] as EntityDefinition[],
  surfaces: [] as SurfaceSchema[],
  workflowAccess: true,
}));
vi.mock("../api", async () => ({
  ...(await vi.importActual<typeof import("../api")>("../api")),
  useWorkspaceAccess: () => ({ data: { can: (code: string) => code !== "Workflow.View" || state.workflowAccess } }),
}));
vi.mock("./api", async () => ({
  ...(await vi.importActual<typeof import("./api")>("./api")),
  useEngineCatalog: () => ({ data: { entities: state.entities } }),
  useEngineDefinitions: () => ({ data: [] }),
  useEngineQuery: () => ({ data: { results: state.surfaces } }),
  useEngineForm: () => ({ data: { draft: { tabs: [], sections: [] } } }),
}));
vi.mock("../navigation", () => ({
  useCrmNavigation: () => ({
    data: { design_pages: [], design_tabs: [], categories: [], preferences: { design_sidebar: null } },
  }),
  useSaveDesignSidebar: () => ({}),
}));
vi.mock("./form-designer", () => ({ FormDesigner: () => <div>form-editor</div>, independentTicketLayout: vi.fn() }));
vi.mock("./official-table-designer", () => ({ OfficialTableDesigner: () => <div>table-editor</div> }));
vi.mock("./page-studio", () => ({ PageEditor: () => <div>surface-editor</div> }));
vi.mock("../workflow/designer", () => ({
  WorkflowDesigner: () => <div>workflow-editor</div>,
  WorkflowTargetDesigner: () => <div>workflow-target-editor</div>,
}));

const entity = (adapter = "", parent: string | null = null) =>
  ({
    id: "root",
    code: "sample",
    title: "نمونه",
    is_active: true,
    adapter,
    parent,
    ...(adapter === "leave_request" ? { design_capabilities: { form: false, table: false, workflow: true } } : {}),
  }) as EntityDefinition;
const surface = (form: boolean, table: boolean) =>
  ({
    code: "sample",
    title: "نمونه",
    path: "/sample",
    native_fields: form ? [{ code: "name" }] : [],
    native_columns: table ? ["نام"] : [],
    definition: { fields: [] },
  }) as unknown as SurfaceSchema;

describe("design capabilities", () => {
  it.each([
    [true, false],
    [false, true],
    [true, true],
    [false, false],
  ])("matches native form=%s and table=%s without inventing a workflow", (form, table) => {
    expect(designCapabilities(undefined, surface(form, table))).toEqual({ form, table, workflow: false });
  });
  it("keeps empty custom entity designers available and inherits native workflow restrictions", () => {
    expect(designCapabilities(entity())).toEqual({ form: true, table: true, workflow: true });
    expect(designCapabilities(entity("", "root"), undefined, entity("unit"))).toEqual({
      form: true,
      table: false,
      workflow: false,
    });
    expect(designCapabilities(entity("unit"), surface(true, false)).table).toBe(false);
    expect(designCapabilities(entity("ticket"), surface(false, true))).toEqual({
      form: true,
      table: true,
      workflow: true,
    });
  });
  it("recognizes existing extra form fields", () => {
    const extra = surface(false, false);
    extra.definition.fields = [{ field: "custom" }];
    expect(designCapabilities(undefined, extra).form).toBe(true);
  });
  it("falls back from unavailable URL tabs and handles sections with no designer", () => {
    expect(availableDesignTab("table", { form: true, table: false, workflow: false })).toBe("layout");
    expect(availableDesignTab("workflow", { form: false, table: true, workflow: false })).toBe("table");
    expect(availableDesignTab("preview", { form: false, table: false, workflow: false })).toBeNull();
    expect(availableDesignTab("invalid", { form: true, table: true, workflow: true })).toBe("layout");
  });
});

function renderWorkspace(
  pageEntity: EntityDefinition | undefined,
  pageSurface: SurfaceSchema | undefined,
  tab: string
) {
  state.entities = pageEntity ? [pageEntity] : [];
  state.surfaces = pageSurface ? [pageSurface] : [];
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={[`/settings/engine?page=sample&tab=${tab}`]}>
      <DesignWorkspace />
    </MemoryRouter>
  );
}

describe("design workspace capability navigation", () => {
  it("opens a page's configured workflow source without matching its code or adapter in the frontend", () => {
    const page = surface(true, true);
    page.workflow_targets = [{ code: "configured-approval", title: "مسیر درخواست" }];
    const html = renderWorkspace(undefined, page, "workflow");
    expect(html).toContain("workflow-target-editor");
    expect(html).not.toContain("surface-editor");
    expect(html).toContain("<strong>گردش‌کار</strong>");
    page.native_fields = [];
    const tableOnly = renderWorkspace(undefined, page, "workflow");
    expect(tableOnly).toContain("<strong>جدول</strong>");
    expect(tableOnly).not.toContain("<strong>فرم و جدول</strong>");
    const native = entity("independent-source");
    native.design_capabilities = { form: false, table: false, workflow: true };
    const dedicated = renderWorkspace(native, undefined, "workflow");
    expect(dedicated).toContain("workflow-editor");
    expect(dedicated).not.toContain("form-editor");
  });
  it.each(["layout", "workflow"])("opens the dedicated leave workflow for URL tab=%s", (tab) => {
    const html = renderWorkspace(entity("leave_request"), undefined, tab);
    expect(html).toContain("workflow-editor");
    expect(html).not.toContain("form-editor");
    expect(html).not.toContain("table-editor");
    expect(html).not.toContain("engine-workspace-advanced");
  });
  it.each(["layout", "table", "workflow"])(
    "hides every primary tab for the organization tree with URL tab=%s",
    (tab) => {
      const html = renderWorkspace(entity("unit"), surface(true, false), tab);
      expect(html).not.toContain("engine-workspace-primary");
      expect(html).not.toContain("engine-workspace-subnav");
      expect(html).not.toContain("<strong>فرم</strong>");
      expect(html).not.toContain("<strong>جدول</strong>");
      expect(html).not.toContain("<strong>گردش‌کار</strong>");
      expect(html).toContain("form-editor");
      expect(html).not.toContain("table-editor");
      expect(html).not.toContain("workflow-editor");
      expect(html).toContain("پیش‌نمایش فرم");
    }
  );
  it("offers a workflow for every ticket subtype even without a separate table", () => {
    const html = renderWorkspace(entity("ticket", "parent"), undefined, "workflow");
    expect(html).toContain("engine-workspace-primary");
    expect(html).toContain("workflow-editor");
    expect(html).not.toContain("table-editor");
  });
  it("keeps preview reachable without adding tabs to a form-only section", () => {
    const html = renderWorkspace(entity("unit"), surface(true, false), "preview");
    expect(html).not.toContain("engine-workspace-primary");
    expect(html).not.toContain("engine-workspace-subnav");
    expect(html).toContain("بازگشت به طراحی");
    expect(html).toContain("form-editor");
  });
  it("keeps actual ticket tables and workflow designers accessible", () => {
    const html = renderWorkspace(entity("ticket"), surface(false, true), "table");
    expect(html).toContain("<strong>جدول</strong>");
    expect(html).toContain("<strong>گردش‌کار</strong>");
    expect(html).toContain("table-editor");
  });
  it("blocks workflow URLs when the account cannot view workflows", () => {
    state.workflowAccess = false;
    const html = renderWorkspace(entity("ticket"), surface(false, true), "workflow");
    state.workflowAccess = true;
    expect(html).not.toContain("<strong>گردش‌کار</strong>");
    expect(html).not.toContain("workflow-editor");
    expect(html).toContain("form-editor");
  });
  it("does not mount an empty native designer", () => {
    const html = renderWorkspace(undefined, surface(false, false), "table");
    expect(html).toContain("این بخش فرم، جدول یا گردش‌کار قابل طراحی ندارد.");
    expect(html).not.toContain("surface-editor");
    expect(html).not.toContain("engine-workspace-primary");
  });
});
