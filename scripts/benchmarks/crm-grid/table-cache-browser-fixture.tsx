import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { api, clearClientSession } from "../../../apps/web/app/crm/api";
import { useTasksTable } from "../../../apps/web/app/crm/table-hooks";
import { useUpdateIssueStatus } from "../../../apps/web/app/crm/api/issues";
import { useUIStore } from "../../../apps/web/app/crm/store";
import { emptyIssueFilters } from "../../../apps/web/app/crm/filter-rules";
const client = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } });
const requests: {
  url: string;
  params: Record<string, unknown>;
  method: string | undefined;
  user: string | undefined;
  aborted: boolean;
}[] = [];
Object.assign(window, { cacheClient: client, cacheRequests: requests });
function identity(id: string) {
  client.setQueryData(["current-user"], { id, displayName: id });
  client.setQueryData(["workspace-access", "cache-fixture"], {
    permissions: ["Issue.View", "Issue.Edit", "Issue.Status.Edit"],
    explanations: [],
  });
}
identity("user-one");
useUIStore.setState({ workspaceSlug: "cache-fixture" });
Object.assign(window, {
  changeUser: identity,
  logout: () => clearClientSession(client),
  revoke: () => client.setQueryData(["workspace-access", "cache-fixture"], { permissions: [], explanations: [] }),
});
api.defaults.adapter = async (config) => {
  const url = config.url ?? "",
    p = config.params ?? {},
    user = client.getQueryData<{ id: string }>(["current-user"])?.id;
  if (url.includes("get-csrf-token"))
    return { data: { csrf_token: "fixture" }, status: 200, statusText: "OK", headers: {}, config };
  if (url.includes("access/me/"))
    return {
      data: { permissions: ["Issue.View", "Issue.Edit", "Issue.Status.Edit"], explanations: [] },
      status: 200,
      statusText: "OK",
      headers: {},
      config,
    };
  if (url.includes("users/me/"))
    return { data: { id: user, display_name: user }, status: 200, statusText: "OK", headers: {}, config };
  const request = { url, params: { ...p }, method: config.method, user, aborted: false };
  requests.push(request);
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(
      resolve,
      config.method === "patch"
        ? 400
        : p.q === "prefetch-slow"
          ? p.page > 2
            ? 1500
            : 30
          : p.q === "slow"
            ? 600
            : p.q === "fast"
              ? 30
              : 250
    );
    config.signal?.addEventListener?.(
      "abort",
      () => {
        clearTimeout(timer);
        request.aborted = true;
        reject(new Error("aborted"));
      },
      { once: true }
    );
  });
  if (config.method === "patch") throw new Error("Synthetic validation failure");
  if (!client.getQueryData<{ permissions: string[] }>(["workspace-access", "cache-fixture"])?.permissions.length)
    throw new Error("Access revoked");
  const page = Number(p.page || 1),
    data = {
      results: [
        {
          kind: "task",
          item: {
            id: `${user}-${p.q || "base"}-${page}`,
            name: `${user}-${p.q || "base"}-${page}`,
            status: "todo",
            created_by: user,
          },
        },
      ],
      count: 4,
      page,
      pages: 4,
      page_size: Number(p.page_size || 25),
      tab_counts: { all: 4 },
    };
  return { data, status: 200, statusText: "OK", headers: {}, config };
};
function Probe() {
  const [page, setPage] = useState(1),
    [q, setQ] = useState("");
  Object.assign(window, { setTablePage: setPage, setTableQuery: setQ });
  const table = useTasksTable({
    view: "mine",
    tab: "all",
    q,
    today: "2026-12-24",
    filters: emptyIssueFilters(),
    page,
    pageSize: 25,
    includeCounts: false,
  });
  const update = useUpdateIssueStatus("cache-fixture"),
    row = table.data?.rows[0];
  return (
    <div>
      <p data-testid="row">{table.error ? "denied" : row ? `${row.id}:${row.status}` : "loading"}</p>
      <button onClick={() => row && update.mutate({ issue: row, status: "Done", nativeValue: "done" })}>mutate</button>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <Probe />
  </QueryClientProvider>
);
