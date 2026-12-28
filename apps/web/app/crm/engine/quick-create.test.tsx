import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { EntityDefinition } from "./api";

const state = vi.hoisted(() => ({
  kind: "issue" as "issue" | "project",
  entities: [] as EntityDefinition[],
  loading: false,
  error: false,
}));

vi.mock("../navigation", () => ({ useCrmLocation: () => ({ pathname: "/projects/project-1" }) }));
vi.mock("../access/components", () => ({
  AccessModal: ({ title, children }: { title: string; children: React.ReactNode }) => (
    <section aria-label={title}>{children}</section>
  ),
}));
vi.mock("../components", () => ({ Skeleton: () => <span>در حال دریافت</span> }));
vi.mock("../store", () => ({
  useUIStore: (select: (value: { createKind: string; setCreateOpen: () => void }) => unknown) =>
    select({ createKind: state.kind, setCreateOpen: () => undefined }),
}));
vi.mock("./api", () => ({
  useEngineCatalog: () => ({ data: { entities: state.entities }, isLoading: state.loading, error: state.error }),
}));
vi.mock("./record-form", () => ({
  EngineRecordForm: ({ code, subtype }: { code: string; subtype: string }) => (
    <div data-form={code} data-subtype={subtype} />
  ),
}));

import QuickCreate from "./quick-create";

const entity = (code: string, title: string, parent: string | null = null, is_active = true) =>
  ({ id: code, code, title, parent, is_active }) as EntityDefinition;

describe("quick create ticket type", () => {
  beforeEach(() => {
    state.kind = "issue";
    state.loading = false;
    state.error = false;
    state.entities = [];
  });

  it("requires a configured ticket type before showing the creation form", () => {
    state.entities = [
      entity("ticket", "تیکت"),
      entity("phone", "تماس تلفنی", "ticket"),
      entity("bug", "خطا", "ticket"),
      entity("old", "نوع غیرفعال", "ticket", false),
      entity("other", "زیرنوع دیگر", "project"),
    ];
    const html = renderToStaticMarkup(<QuickCreate />);
    expect(html).toContain("نوع تیکت را انتخاب کنید");
    expect(html).toContain('value="phone"');
    expect(html).toContain('value="bug"');
    expect(html).not.toContain("نوع غیرفعال");
    expect(html).not.toContain("زیرنوع دیگر");
    expect(html).not.toContain('data-form="ticket"');
  });

  it("shows the manager's ticket type order in the creation selector", () => {
    state.entities = [
      entity("ticket", "تیکت"),
      { ...entity("ticket-phone", "تماس تلفنی", "ticket"), ticket_type_order: 7 },
      { ...entity("ticket-support-solved", "حل پشتیبانی", "ticket"), ticket_type_order: 1 },
      { ...entity("ticket-bug", "خطا", "ticket"), ticket_type_order: 2 },
      { ...entity("ticket-other", "سایر", "ticket"), ticket_type_order: 6 },
    ];
    const html = renderToStaticMarkup(<QuickCreate />);
    expect(html.indexOf('value="ticket-support-solved"')).toBeLessThan(html.indexOf('value="ticket-bug"'));
    expect(html.indexOf('value="ticket-bug"')).toBeLessThan(html.indexOf('value="ticket-phone"'));
    expect(html).toContain("حل پشتیبانی");
    expect(html).toContain('value="ticket-other">سایر</option>');
    expect(html).not.toContain("با پشتیبانی حل شد");
  });

  it("keeps the project form available without ticket types", () => {
    state.kind = "project";
    const html = renderToStaticMarkup(<QuickCreate />);
    expect(html).toContain('data-form="project"');
    expect(html).not.toContain("نوع تیکت را انتخاب کنید");
  });
  it("opens the configured default type immediately without relying on its title or identifier", () => {
    state.entities = [
      entity("ticket", "تیکت"),
      { ...entity("configured-support", "عنوان دلخواه پشتیبانی", "ticket"), ticket_type_default: true },
      entity("phone", "تماس تلفنی", "ticket"),
    ];
    const html = renderToStaticMarkup(<QuickCreate />);
    expect(html).toContain('data-form="ticket" data-subtype="configured-support"');
    expect(html).toContain('value="configured-support" selected=""');
  });
  it("does not select an inactive or unauthorized default type", () => {
    state.entities = [
      entity("ticket", "تیکت"),
      { ...entity("inactive", "غیرفعال", "ticket", false), ticket_type_default: true },
      { ...entity("denied", "فاقد مجوز", "ticket"), ticket_type_default: true, can_create: false },
      entity("phone", "تماس تلفنی", "ticket"),
    ];
    const html = renderToStaticMarkup(<QuickCreate />);
    expect(html).not.toContain('data-form="ticket"');
    expect(html).not.toContain('value="denied"');
  });

  it("blocks untyped creation when the type catalog fails", () => {
    state.error = true;
    const html = renderToStaticMarkup(<QuickCreate />);
    expect(html).toContain("فهرست نوع‌های تیکت دریافت نشد");
    expect(html).not.toContain('data-form="ticket"');
  });
});
