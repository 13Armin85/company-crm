import { WORK_STATUS_LABELS, WORK_STATUS_UI } from "../../../apps/web/app/crm/work-statuses";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router";
import { WorkListPage } from "../../../apps/web/app/crm/pages/issues";
import { api } from "../../../apps/web/app/crm/api";
import { useUIStore } from "../../../apps/web/app/crm/store";
import "../../../apps/web/styles/index.css";
import "../../../apps/web/styles/work-list.css";
const types = [
  ["support-solved", "پشتیبانی نرم افزار"],
  ["bug", "خطای نرم افزار"],
  ["feature", "قابلیت نرم افزار"],
  ["update", "به روز رسانی نرم افزار"],
  ["it-service", "خدمات فناوری اطلاعات"],
  ["administrative", "اداری"],
  ["phone", "تماس تلفنی"],
  ["other", "سایر"],
  ["custom", "نوع سفارشی شرکت"],
].map(([code, title], i) => ({
  id: code,
  code: `ticket-${code}`,
  title,
  parent: "root",
  is_active: true,
  ticket_type_order: i,
}));
const client = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: Infinity, refetchOnWindowFocus: false } },
});
const user = {
  id: "fixture-owner",
  displayName: "کاربر آزمایشی",
  email: "fixture@example.test",
  initials: "آ",
  timeZone: "Asia/Tehran",
};
useUIStore.setState({ workspaceSlug: "work-fixture" });
client.setQueryData(["current-user"], user);
client.setQueryData(["workspace-access", "work-fixture"], {
  permissions: ["Issue.View", "Issue.ViewAll", "Issue.Create", "Export.Data", "Issue.Edit", "Issue.Status.Edit"],
  is_admin: false,
});
client.setQueryData(["entity-engine", "work-fixture", "catalog", "catalog/"], {
  entities: [{ id: "root", code: "ticket", parent: null, is_active: true }, ...types],
});
const requests: Record<string, unknown>[] = [];
const statuses = new Map<string, string>();
const states = Object.entries(WORK_STATUS_LABELS).map(([code, title]) => ({
  id: `state-${code}`,
  name: title,
  group:
    WORK_STATUS_UI[code as keyof typeof WORK_STATUS_UI] === "Done"
      ? "completed"
      : WORK_STATUS_UI[code as keyof typeof WORK_STATUS_UI] === "Todo"
        ? "unstarted"
        : "started",
}));
const projectMode = new URLSearchParams(location.search).has("project");
Object.assign(window, {
  fixturePatches: [],
  fixtureStates: states,
  fixtureStateFetches: 0,
  fixtureFailWrite: false,
  fixtureRevoke: () =>
    client.setQueryData(["workspace-access", "work-fixture"], {
      permissions: ["Issue.View", "Issue.ViewAll", "Issue.Edit"],
      explanations: [],
    }),
});
Object.assign(window, { workRequests: requests });
const probe = window as unknown as Window & {
  fixturePatches: { url: string; body: Record<string, unknown> }[];
  fixtureStateFetches: number;
  fixtureFailWrite: boolean;
};
api.defaults.adapter = async (config) => {
  const url = config.url ?? "";
  let data: unknown = {};
  if (url.includes("get-csrf-token")) data = { csrf_token: "fixture" };
  else if (config.method === "patch") {
    const body = (typeof config.data === "string" ? JSON.parse(config.data) : config.data) as Record<string, unknown>;
    probe.fixturePatches.push({ url, body });
    await new Promise((resolve) => setTimeout(resolve, 80));
    if (probe.fixtureFailWrite) throw new Error("Synthetic validation error");
    const id = url.replace(/\/$/, "").split("/").at(-1)!;
    statuses.set(id, String(body.status ?? body.state_id).replace("state-", ""));
    data = { id };
  } else if (url.endsWith("/states/")) {
    probe.fixtureStateFetches++;
    data = states;
  } else if (url.includes("tasks/table/")) {
    const p = config.params ?? {};
    requests.push({ ...p });
    const chosen = p.ticket_types == null ? null : String(p.ticket_types).split(",");
    const all = Array.from({ length: 36 }, (_, i) => ({
      kind: projectMode ? "issue" : "task",
      item: {
        project_id: projectMode ? "project" : undefined,
        project_detail: projectMode ? { id: "project", name: "پروژه آزمایشی", identifier: "PRJ" } : undefined,
        state_detail: projectMode
          ? states.find((s) => s.id === `state-${statuses.get(`task-${i}`) || "todo"}`)
          : undefined,
        id: `task-${i}`,
        name: `کار آزمایشی ${i + 1}`,
        status: statuses.get(`task-${i}`) || "todo",
        priority: "medium",
        sequence_id: i + 1,
        created_by: "fixture-owner",
      },
      ticket_type: { id: types[i % types.length].id, title: types[i % types.length].title },
      code: types[i % types.length].code,
    }));
    const rows = all.filter((r) => !chosen || chosen.includes(r.code)).filter((r) => !p.q || r.item.name.includes(p.q));
    const page = Number(p.page ?? 1),
      size = Number(p.page_size ?? 25);
    data = {
      project_states: projectMode ? { project: states } : {},
      results: p.counts_only === "true" ? [] : rows.slice((page - 1) * size, page * size),
      count: rows.length,
      page,
      pages: Math.max(1, Math.ceil(rows.length / size)),
      page_size: size,
      tab_counts: {
        all: rows.length,
        in_progress: 0,
        referred: 0,
        unreferred: rows.length,
        active: rows.length,
        overdue: 0,
        closed: 0,
        portal: 0,
        unassigned: rows.length,
      },
    };
  } else if (url.includes("surfaces/"))
    data = {
      code: "ticket",
      title: "کارها",
      definition: { native: {}, fields: [] },
      native_fields: [],
      native_columns: [],
      engine_fields: [],
      schema: { fields: [], sections: [] },
    };
  else if (url.includes("catalog/")) data = { entities: types };
  else if (url.includes("access/me/"))
    data = {
      permissions: ["Issue.View", "Issue.ViewAll", "Issue.Create", "Export.Data", "Issue.Edit", "Issue.Status.Edit"],
    };
  else if (url.includes("users/me/")) data = { id: "fixture-owner", display_name: "کاربر آزمایشی" };
  else data = [];
  return { data, status: 200, statusText: "OK", headers: {}, config };
};
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <BrowserRouter>
      <main style={{ padding: 16, maxWidth: 1440, margin: "auto" }} dir="rtl">
        <WorkListPage personal={location.pathname.includes("my-work")} />
      </main>
    </BrowserRouter>
  </QueryClientProvider>
);
