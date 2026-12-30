import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import {
  configureNativeFields,
  SurfaceFieldValue,
  SurfaceTable,
  visibleSurfaceColumns,
  workValueColumns,
} from "./surface";
import type { SchemaField } from "@plane/ui";
import type { NativeField, SurfaceSchema } from "./surface";
import { createTableTabId, reorderColumn } from "./page-studio";
import { useUIStore } from "../store";
import { WorkTable } from "./work-table";
import { mapIssue, mapWorkspaceTask } from "../api/mappers";

// Static markup has no scroll viewport. Inspect the full set of table cells.
vi.mock(import("@plane/ui"), async (importOriginal) => {
  const ui = await importOriginal();
  return {
    ...ui,
    DataGrid: ((props) => <ui.DataGrid {...props} virtualize={false} />) as typeof ui.DataGrid,
  };
});

const native: NativeField = {
  code: "description",
  title: "توضیح",
  kind: "long_text",
  required: false,
  locked: false,
  aliases: [],
};

describe("work table value projections", () => {
  it("loads configured columns and their selector dependencies without changing other surfaces", () => {
    const fields = [
      { code: "assignee", config: { depends_on: "project" } },
      { code: "project", config: {} },
      { code: "title", config: {} },
    ] as SchemaField[];
    expect(workValueColumns("ticket", ["engine:title", "engine:assignee", "native:عملیات"], fields)).toEqual([
      "title",
      "assignee",
      "project",
    ]);
    expect(workValueColumns("roles", ["field:score"], fields)).toBeUndefined();
    expect(workValueColumns("ticket", ["field:legacy_note"], fields)).toBeUndefined();
    expect(workValueColumns("ticket", ["native:عنوان کار"], fields)).toBeUndefined();
  });
});

describe("persistent table operations", () => {
  it.each(["project", "workspace"])("shows every current %s receiver in the table", (scope) => {
    const recipients = [
      { id: "first", display_name: "گیرندهٔ یک" },
      { id: "second", display_name: "گیرندهٔ دو" },
      { id: "third", display_name: "گیرندهٔ سه" },
    ];
    const raw = { id: "multiple", name: "Multiple recipients", assignee_details: recipients };
    const issue = scope === "project" ? mapIssue(raw, "project") : mapWorkspaceTask(raw, []);
    const client = new QueryClient();
    const html = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <WorkTable issues={[issue]} readOnly />
        </MemoryRouter>
      </QueryClientProvider>
    );
    const cell = html.split('<td data-column="native:مسئول"')[1]?.split("</td>")[0] || html;
    for (const recipient of recipients) expect(cell).toContain(recipient.display_name);
    expect(cell).toContain("data-overflow-text");
  });
  it.each(["project", "workspace"])(
    "renders the immutable creator separately from the current %s recipient",
    (scope) => {
      const raw = {
        id: "ticket-one",
        name: "Ticket",
        created_by: "creator",
        created_by_detail: { id: "creator", display_name: "Original creator" },
        assignee_details: [{ id: "receiver", display_name: "Current receiver" }],
        assignee_id: "receiver",
        assignee_detail: { id: "receiver", display_name: "Current receiver" },
      };
      const issue = scope === "project" ? mapIssue(raw, "project", [], []) : mapWorkspaceTask(raw, []);
      const client = new QueryClient();
      const html = renderToStaticMarkup(
        <QueryClientProvider client={client}>
          <MemoryRouter>
            <WorkTable issues={[issue]} readOnly />
          </MemoryRouter>
        </QueryClientProvider>
      );
      expect(html).toContain("ایجادکنندهٔ تیکت");
      expect(html).toContain("Current receiver");
      expect(html).toContain('data-column="native:ایجادکنندهٔ تیکت"');
      const creatorCell = html.split('<td data-column="native:ایجادکنندهٔ تیکت"')[1]?.split("</td>")[0];
      expect(creatorCell).toContain("Original creator");
      expect(creatorCell).not.toContain("Current receiver");
    }
  );
  it("shows the creator column in existing work tables and saved tabs", () => {
    const creator = "native:ایجادکنندهٔ تیکت";
    const provided = ["native:عنوان کار", "native:مسئول", creator, "native:عملیات"];
    expect(visibleSurfaceColumns(["native:عنوان کار", "native:مسئول"], provided, [], false)).toEqual([
      "native:عنوان کار",
      "native:مسئول",
      creator,
      "native:عملیات",
    ]);
    expect(visibleSurfaceColumns([creator, "native:عنوان کار"], provided, [], false)).toEqual([
      creator,
      "native:عنوان کار",
      "native:عملیات",
    ]);
    expect(visibleSurfaceColumns(["native:عنوان کار"], provided, [creator], false)).toEqual([
      "native:عنوان کار",
      creator,
      "native:عملیات",
    ]);
  });
  it("adds the work duration next to the deadline on an existing tab", () => {
    const title = "native:عنوان کار";
    const deadline = "native:مهلت انجام";
    const duration = "native:زمان انجام";
    const actions = "native:عملیات";
    expect(visibleSurfaceColumns([deadline, title], [title, deadline, duration, actions], [], true)).toEqual([
      deadline,
      duration,
      title,
      actions,
    ]);
  });
  it("keeps row operations when saved or personal columns omit them", () => {
    expect(
      visibleSurfaceColumns(["native:عنوان کار"], ["native:عنوان کار", "native:عملیات"], ["native:عملیات"], false)
    ).toEqual(["native:عنوان کار", "native:عملیات"]);
  });
  it("preserves hidden data columns without duplicating operations", () => {
    expect(
      visibleSurfaceColumns(
        ["native:عنوان کار", "native:عملیات"],
        ["native:عنوان کار", "native:عملیات"],
        ["native:عنوان کار"],
        true
      )
    ).toEqual(["native:عملیات"]);
  });
  it("does not add operations to a table that never provided them", () => {
    expect(visibleSurfaceColumns(["native:نام"], ["native:نام"], [], false)).toEqual(["native:نام"]);
  });
});

describe("native form customization", () => {
  it("renders names from the authorized page batch without waiting for cell option requests", () => {
    const client = new QueryClient();
    const html = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <SurfaceFieldValue
          code="ticket"
          recordId="work-one"
          value="municipality-one"
          field={{
            id: "city",
            code: "city",
            title: "شهرداری",
            kind: "relation",
            config: {},
            binding: { field: "city" },
            is_active: true,
          }}
          labels={{ "municipality-one": { title: "شهرداری مرکزی" } }}
        />
      </QueryClientProvider>
    );
    expect(html).toContain("شهرداری مرکزی");
    expect(html).not.toContain("municipality-one");
    expect(html).not.toContain("در حال دریافت نام");
    expect(client.isFetching()).toBe(0);
    expect(client.getQueryCache().findAll({ queryKey: ["entity-engine", "", "surface-labels"] })).toHaveLength(0);
  });
  it("shows the configured lookup color beside a table value", () => {
    const client = new QueryClient();
    client.setQueryData(
      ["entity-engine", "", "surface-labels", "ticket", "", "task_status", undefined, "in_progress"],
      { in_progress: { id: "in_progress", title: "در حال انجام", color: "#2563eb" } }
    );
    const html = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <SurfaceFieldValue
          code="ticket"
          recordId="ticket-one"
          field={{
            id: "task_status",
            code: "task_status",
            title: "وضعیت",
            kind: "select",
            lookup: "task-status",
            config: {},
            binding: { field: "task_status" },
            is_active: true,
          }}
          value="in_progress"
        />
      </QueryClientProvider>
    );
    expect(html).toContain("در حال انجام");
    expect(html).toContain("surface-value-chip");
    expect(html).toContain("#2563eb");
  });
  it("shows a configured label and help for an explicitly bound standalone input", () => {
    const html = renderToStaticMarkup(
      <>
        {configureNativeFields(<textarea data-surface-field="description" defaultValue="شرح ثبت‌شده" />, [
          { ...native, title: "شرح فعالیت", help_text: "نتیجهٔ کار را بنویسید" },
        ])}
      </>
    );
    expect(html).toContain("شرح فعالیت");
    expect(html).toContain("نتیجهٔ کار را بنویسید");
    expect(html).toContain("شرح ثبت‌شده");
  });
  it("uses saved titles and placeholders without losing the original input value or identity", () => {
    const html = renderToStaticMarkup(
      <>
        {configureNativeFields(
          <label>
            <span>توضیح</span>
            <textarea name="description" defaultValue="متن قبلی" />
          </label>,
          [
            {
              ...native,
              title: "جزئیات درخواست",
              aliases: ["توضیح"],
              placeholder: "مشکل را توضیح دهید",
              help_text: "شمارهٔ خطا را هم وارد کنید",
            },
          ]
        )}
      </>
    );
    expect(html).toContain("جزئیات درخواست");
    expect(html).toContain('placeholder="مشکل را توضیح دهید"');
    expect(html).toContain('name="description"');
    expect(html).toContain("متن قبلی");
    expect(html).toContain("شمارهٔ خطا را هم وارد کنید");
  });
  it("creates distinct valid table tab identifiers on plain HTTP without randomUUID", () => {
    vi.stubGlobal("crypto", { getRandomValues: globalThis.crypto.getRandomValues.bind(globalThis.crypto) });
    try {
      const first = createTableTabId(),
        second = createTableTabId();
      expect(first).toMatch(/^[a-zA-Z0-9_-]{1,80}$/);
      expect(second).not.toBe(first);
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("removes a hidden input while preserving unrelated controls", () => {
    const html = renderToStaticMarkup(
      <>
        {configureNativeFields(
          <div>
            <label>
              <span>توضیح</span>
              <textarea defaultValue="old" />
            </label>
            <button type="submit">ذخیره</button>
          </div>,
          [{ ...native, hidden: true }]
        )}
      </>
    );
    expect(html).not.toContain("textarea");
    expect(html).toContain("ذخیره");
  });
  it("applies and clears required on the original native input", () => {
    const content = (
      <label>
        <span>توضیح</span>
        <textarea required />
      </label>
    );
    expect(renderToStaticMarkup(<>{configureNativeFields(content, [native])}</>)).not.toContain("required");
    expect(renderToStaticMarkup(<>{configureNativeFields(content, [{ ...native, required: true }])}</>)).toContain(
      'required=""'
    );
  });
  it("keeps the column order immutable when moving a column", () => {
    const columns = ["native:نام نقش", "field:score", "native:توضیح"];
    expect(reorderColumn(columns, 1, -1)).toEqual(["field:score", "native:نام نقش", "native:توضیح"]);
    expect(columns).toEqual(["native:نام نقش", "field:score", "native:توضیح"]);
    expect(reorderColumn(columns, 0, -1)).toEqual(columns);
  });
  it("uses the backend column order and extra values in an existing table", () => {
    const slug = "",
      id = "a13e6fae-6e53-4ff2-bdf4-ed2cec808bb8";
    const client = new QueryClient();
    const data: SurfaceSchema = {
      code: "roles",
      title: "نقش‌ها",
      path: "/roles",
      engine: null,
      revision: 1,
      native_fields: [],
      native_columns: ["نام نقش", "توضیح"],
      engine_fields: [],
      definition: { native: {}, fields: [{ field: "score" }], columns: ["field:score", "native:نام نقش"] },
      schema: {
        entity: "roles",
        title: "اضافی",
        schema_version: 1,
        layout: { tabs: [], sections: [] },
        fields: [
          {
            id: "score",
            code: "score",
            title: "امتیاز",
            kind: "integer",
            config: {},
            binding: { field: "score" },
            is_active: true,
          },
        ],
      },
    };
    client.setQueryData(["entity-engine", slug, "surface", "surfaces/roles/"], data);
    client.setQueryData(["entity-engine", slug, "surface-values", "roles", id, "labels", { table_scope: "" }], {
      values: { [id]: { score: 7 } },
      labels: {},
    });
    const renderTable = () =>
      renderToStaticMarkup(
        <QueryClientProvider client={client}>
          <MemoryRouter>
            <SurfaceTable code="roles">
              <thead>
                <tr>
                  <th>نام نقش</th>
                  <th>توضیح</th>
                </tr>
              </thead>
              <tbody>
                <tr key={id}>
                  <td>پشتیبانی</td>
                  <td>متن مخفی جدول</td>
                </tr>
              </tbody>
            </SurfaceTable>
          </MemoryRouter>
        </QueryClientProvider>
      );
    const html = renderTable();
    expect(html).toMatch(/<td data-column="field:score"[^>]*>.*?<span class="crm-auto-scroll">7<\/span>/);
    const header = html.split("<thead>")[1].split("</thead>")[0];
    expect(header.indexOf('data-column="field:score"')).toBeLessThan(header.indexOf('data-column="native:نام نقش"'));
    expect(html).not.toContain("متن مخفی جدول");
    client.setQueryData(["entity-engine", slug, "surface", "surfaces/roles/"], {
      ...data,
      schema: { ...data.schema, fields: [] },
      table_fields: [{ ...data.schema.fields[0], hidden_from_form: true }],
    });
    const hiddenFromForm = renderTable();
    expect(hiddenFromForm).toContain('data-column="field:score"');
    expect(hiddenFromForm).toMatch(/<td data-column="field:score"[^>]*>.*?<span class="crm-auto-scroll">7<\/span>/);
    expect(hiddenFromForm).not.toContain("فیلد غیرفعال");
    vi.stubGlobal("localStorage", {
      getItem: (key: string) =>
        key === "crm-table-tabs:roles:columns"
          ? JSON.stringify([{ tabId: "__main__", hidden: ["field:score"] }])
          : null,
    });
    try {
      const filtered = renderTable();
      expect(filtered).not.toContain('data-column="field:score"');
      expect(filtered).not.toContain('<td data-column="field:score">7</td>');
      expect(filtered).toContain('data-column="native:نام نقش"');
    } finally {
      vi.unstubAllGlobals();
    }
    client.setQueryData(["workspace-access", useUIStore.getState().workspaceSlug], {
      can: (permission: string) => permission === "View.Personal.Create",
    });
    client.setQueryData(["entity-engine", slug, "surface", "surfaces/roles/"], { ...data, engine: "role" });
    client.setQueryData(["entity-engine", slug, "views", "entities/role/views/"], {
      default_id: "personal-view",
      official_id: "official-view",
      results: [],
    });
    const personalEntry = renderTable();
    expect(personalEntry).not.toContain('href="/entities/role?layout=table"');
    expect(personalEntry).toContain('data-column="native:نام نقش"');
    expect(personalEntry).toContain("تنظیم جدول");
    expect(personalEntry).not.toContain("engine-view-controls");
    client.setQueryData(["entity-engine", slug, "surface", "surfaces/ticket/"], {
      ...data,
      code: "ticket",
      engine: null,
      definition: { ...data.definition, columns: ["native:عنوان کار"] },
      schema: { ...data.schema, fields: [{ ...data.schema.fields[0], code: "title", title: "موضوع درخواست" }] },
    });
    const titleHtml = renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <SurfaceTable code="ticket">
            <thead>
              <tr>
                <th>عنوان کار</th>
              </tr>
            </thead>
            <tbody>
              <tr key="ticket-1">
                <td>خطای ورود</td>
              </tr>
            </tbody>
          </SurfaceTable>
        </MemoryRouter>
      </QueryClientProvider>
    );
    expect(titleHtml).toContain('data-column="native:عنوان کار"');
    expect(titleHtml).toContain("موضوع درخواست");
    client.clear();
  });
});
