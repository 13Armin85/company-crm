import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { MainTableGrid } from "./main-table-grid";
import { independentTicketLayout } from "./form-designer";
import { overdueAlarmKey } from "../ticket/deadline-actions";
import { presentNotification } from "../notification-presentation";

describe("ticket action controls", () => {
  it("selects a page without removing data columns or row actions", () => {
    const html = renderToStaticMarkup(
      <MainTableGrid
        storageKey="bulk-contract"
        columns={[
          { field: "title", title: "عنوان", width: 200 },
          { field: "native:عملیات", title: "عملیات", width: 100 },
        ]}
        rows={[{ id: "a" }, { id: "b" }]}
        renderCell={(row, col) => (col.field === "title" ? row.id : <button>ارجاع</button>)}
        selection={{ ids: ["a"], onChange: vi.fn(), label: (id) => `تیکت ${id}` }}
      />
    );
    expect(html).toContain("انتخاب ردیف‌های این صفحه");
    expect(html).toContain("انتخاب تیکت a");
    expect(html).toContain("انتخاب تیکت b");
    expect(html.match(/checked=""/g)).toHaveLength(1);
    expect(html.match(/>ارجاع<\/button>/g)).toHaveLength(2);
  });
  it("seeds a type form once, keeping the base immutable and allowing independent edits", () => {
    const base = {
      tabs: [],
      sections: [{ id: "base", columns: 2 as const, bindings: [{ field: "title", source: "name" }] }],
    };
    const type = { tabs: [], sections: [{ id: "specific", columns: 1 as const, bindings: [{ field: "reason" }] }] };
    const own = independentTicketLayout(type, base);
    expect(own.independent).toBe(true);
    expect(own.sections.map((s) => s.id)).toEqual(["base", "type-specific"]);
    expect(independentTicketLayout(own, base)).toBe(own);
    own.sections[0].bindings[0].field = "changed";
    expect(base.sections[0].bindings[0].field).toBe("title");
    expect(base.sections).toHaveLength(1);
  });
  it("identifies each overdue occurrence by its server deadline", () => {
    expect(overdueAlarmKey({ id: "a", target_at: "2026-12-09" })).not.toBe(
      overdueAlarmKey({ id: "a", target_at: "2026-12-10" })
    );
  });
  it("opens the specific extension request carried by a notification", () => {
    const item = presentNotification({
      id: "n",
      entity_name: "issue",
      entity_identifier: "ticket",
      data: { crm_event: { kind: "ticket_extension", extension_id: "extension" } },
    });
    expect(item.ticketExtensionId).toBe("extension");
    expect(item.entityId).toBe("ticket");
  });
});
