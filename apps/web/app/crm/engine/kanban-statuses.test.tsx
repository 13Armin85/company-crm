import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { WORK_STATUS_LABELS } from "../work-statuses";
import { isWorkStatusField, resolveWorkKanbanValue, workKanbanColumns } from "./kanban-statuses";
import { ViewRenderer } from "./view-renderers";
import type { ViewDefinition, ViewField, ViewResult } from "./view-types";

const field: ViewField = {
  code: "ticket_state",
  field_code: "ticket_state",
  options_entity: "ticket",
  title: "وضعیت",
  kind: "select",
  config: { provider: "work_states" },
  operators: ["eq"],
  filterable: true,
  table_visible: true,
  searchable: true,
};
const definition: ViewDefinition = {
  version: 1,
  type: "kanban",
  columns: [{ field: "title", width: 180 }],
  sort: [],
  settings: { kanban_field: field.code },
};
const labels = {
  ...Object.fromEntries(Object.entries(WORK_STATUS_LABELS).map(([code, title]) => [code, { title }])),
  "project-a-doing": { title: "در حال انجام" },
  "project-b-doing": { title: "In Progress" },
};
const data: ViewResult = {
  definition,
  labels: { [field.code]: labels },
  count: Object.keys(labels).length,
  page: 1,
  page_size: 100,
  warnings: [],
  totals: {},
  groups: [],
  results: Object.keys(labels).map((value) => ({
    id: value,
    title: "Card " + value,
    number: "N-" + value,
    revision: 1,
    is_active: true,
    can_edit: false,
    values: { title: "Card " + value, [field.code]: value },
    styles: { row: {}, cells: {}, badges: {} },
  })),
};
const render = (type: "kanban" | "list") =>
  renderToStaticMarkup(
    <MemoryRouter>
      <ViewRenderer
        code="ticket"
        definition={{ ...definition, type }}
        data={data}
        fields={[field]}
        onChange={() => {}}
        selected={[]}
        onSelect={() => {}}
        onMove={async () => {}}
        calendarDate="2026-12-11"
        onCalendarDate={() => {}}
      />
    </MemoryRouter>
  );

describe("work status columns in saved views", () => {
  it("groups project-native IDs and workspace codes while leaving other statuses in list views", () => {
    const markup = render("kanban");
    expect(markup.match(/<h3>/g)).toHaveLength(5);
    expect(workKanbanColumns(labels).map((column) => column.title)).toEqual([
      "باز",
      "در صف انجام",
      "در حال انجام",
      "انجام شده",
      "مرج شده",
    ]);
    expect(markup).toContain("Card project-a-doing");
    expect(markup).toContain("Card project-b-doing");
    expect(markup).toContain("Card merged");
    for (const code of ["review", "testing", "closed", "impossible", "test_passed"]) {
      expect(markup).not.toContain("Card " + code);
      expect(render("list")).toContain("Card " + code);
    }
    expect(Object.keys(labels)).toHaveLength(Object.keys(WORK_STATUS_LABELS).length + 2);
  });
  it("does not reinterpret unrelated kanban fields as work statuses", () => {
    expect(isWorkStatusField({ ...field, config: {}, lookup: "other-workflow" })).toBe(false);
    expect(isWorkStatusField({ ...field, config: {}, lookup: "task-status" })).toBe(true);
  });
  it("resolves each moved card against its own record and rejects disabled targets", async () => {
    const load = vi.fn().mockResolvedValue({ results: [{ id: "native-queue", title: "در صف انجام" }] });
    expect(await resolveWorkKanbanValue(field, "record-in-project-b", "queued", load)).toBe("native-queue");
    expect(load).toHaveBeenCalledWith(
      field,
      expect.objectContaining({ record: "record-in-project-b", record_scope: "true" })
    );
    load.mockResolvedValue({ results: [{ id: "native-test", title: "در حال تست" }] });
    await expect(resolveWorkKanbanValue(field, "record-in-project-b", "in_progress", load)).rejects.toThrow();
    load.mockResolvedValue({ results: [{ id: "native-doing", title: "در حال انجام", disabled: true }] });
    await expect(resolveWorkKanbanValue(field, "record-in-project-b", "in_progress", load)).rejects.toThrow();
    load.mockResolvedValue({ results: [{ id: "configured-state", code: "in_progress", title: "پیاده‌سازی" }] });
    expect(await resolveWorkKanbanValue(field, "record-in-project-b", "in_progress", load)).toBe("configured-state");
    expect(
      workKanbanColumns({ "configured-state": { code: "in_progress", title: "پیاده‌سازی" } })[2].values.has(
        "configured-state"
      )
    ).toBe(true);
  });
});
