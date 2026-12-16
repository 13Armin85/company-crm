import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SchemaField } from "@plane/ui";
import type { Issue } from "../types";
import type { SurfaceSchema } from "./surface";
import { WORK_STATUS_LABELS, WORK_STATUS_UI } from "../work-statuses";

const access = vi.hoisted(() => ({ allowed: true, user: "receiver" }));
vi.mock("../api", async (original) => ({
  ...(await original<object>()),
  useCurrentUser: () => ({ data: { id: access.user } }),
  useWorkspaceAccess: () => ({ data: { can: () => access.allowed } }),
  useUpdateIssueStatus: () => ({ mutate: vi.fn(), isPending: false }),
  useStates: () => ({ data: [] }),
}));
vi.mock("@plane/ui", async (original) => ({
  ...(await original<object>()),
  SearchableSelect: ({
    label,
    value,
    options,
    disabled,
  }: {
    label: string;
    value: string;
    options: { id: string; title: string }[];
    disabled?: boolean;
  }) => (
    <select aria-label={label} value={value} disabled={disabled} onChange={() => {}}>
      {options.map((option) => (
        <option key={option.id} value={option.id}>
          {option.title}
        </option>
      ))}
    </select>
  ),
}));
import { WorkTable } from "./work-table";

function renderStatus(scope: "project" | "workspace", readonly = false, locked = false, projectName?: string): string {
  const field = {
    id: "status-field",
    code: "ticket_status",
    title: "وضعیت",
    kind: "select",
    is_active: true,
    config: { readonly: locked },
    binding: { field: "ticket_status", source: "work_status" },
    options_surface: "ticket",
  } as SchemaField;
  const schema = {
    code: "ticket",
    title: "تیکت",
    engine: null,
    revision: 1,
    native_fields: [],
    engine_fields: [],
    table_fields: [field],
    definition: { native: {}, fields: [], columns: ["native:پروژه", "engine:ticket_status"] },
    schema: { entity: "ticket", fields: [], layout: { tabs: [], sections: [] } },
  } as unknown as SurfaceSchema;
  const issue = {
    id: "work-one",
    name: "کار آزمایشی",
    scope,
    projectId: "project",
    projectName,
    status: "Todo",
    statusCode: "todo",
    ...(scope === "project"
      ? {
          stateId: "state-todo",
          statusOptions: Object.entries(WORK_STATUS_LABELS).map(([code, title]) => ({
            id: `state-${code}`,
            title,
            status: WORK_STATUS_UI[code],
          })),
        }
      : {}),
    priority: "None",
    createdAt: "2026-12-07T08:00:00Z",
    assignee: { id: "receiver", displayName: "گیرنده" },
  } as Issue;
  const client = new QueryClient();
  client.setQueryData(["entity-engine", "", "surface", "surfaces/ticket/"], schema);
  client.setQueryData(["entity-engine", "", "surface-values", "ticket", issue.id, field.code, "labels"], {
    values: { [issue.id]: { [field.code]: "todo" } },
    labels: {},
  });
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <WorkTable issues={[issue]} readOnly={readonly} />
      </MemoryRouter>
    </QueryClientProvider>
  );
  client.clear();
  return html;
}

it("displays the selected administrative project and retains the unselected fallback", () => {
  const selected = renderStatus("workspace", false, false, "پروژه انتخابی اداری");
  expect(selected).toContain("پروژه انتخابی اداری");
  expect(selected).not.toContain("خارج از پروژه");
  expect(renderStatus("workspace")).toContain("خارج از پروژه");
});

describe("editable work-table status columns", () => {
  beforeEach(() => {
    access.allowed = true;
  });
  it.each(["project", "workspace"] as const)(
    "keeps all status choices interactive for a configured %s column",
    (scope) => {
      const html = renderStatus(scope);
      expect(html).toContain('data-column="engine:ticket_status"');
      expect(html).toContain('aria-label="تغییر وضعیت کار آزمایشی"');
      for (const title of Object.values(WORK_STATUS_LABELS)) expect(html).toContain(title);
      const statusSelect = html.match(/<select[^>]*aria-label="تغییر وضعیت کار آزمایشی"[^>]*>/)?.[0];
      expect(statusSelect).toBeDefined();
      expect(statusSelect).not.toContain('disabled=""');
    }
  );
  it("keeps field-level locks and read-only tables noninteractive", () => {
    expect(renderStatus("project", false, true)).not.toContain('aria-label="تغییر وضعیت');
    expect(renderStatus("workspace", true)).not.toContain('aria-label="تغییر وضعیت');
    access.allowed = false;
    expect(renderStatus("project")).not.toContain('aria-label="تغییر وضعیت');
  });
});
