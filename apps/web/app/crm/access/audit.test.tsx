import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AccessAuditRows, auditDifferences } from "./audit";
import type { AccessAuditEvent } from "./audit";

const event: AccessAuditEvent = {
  id: "e1",
  created_at: "2026-12-10T10:00:00Z",
  action: "role.permissions",
  title: "تغییر مجوزهای نقش",
  actor: { id: "admin", name: "مدیر" },
  subject: { id: "r1", kind: "role", name: "پشتیبان" },
  before_known: true,
  before: { permissions: { "Issue.View": "مشاهدهٔ کار" }, users: { u1: "کاربر اول" } },
  after: { permissions: { "Issue.Edit": "ویرایش کار" }, users: { u1: "کاربر اول" } },
  changes: {},
};
describe("live access audit", () => {
  it("distinguishes granted and removed capabilities by their stable code", () => {
    const changes = auditDifferences(event);
    expect(changes).toHaveLength(2);
    expect(changes.find((row) => row.added)?.value).toBe("ویرایش کار");
    expect(changes.find((row) => !row.added)?.value).toBe("مشاهدهٔ کار");
  });
  it("shows actor, role, affected people and full timestamp without executing names", () => {
    const html = renderToStaticMarkup(
      <AccessAuditRows events={[{ ...event, actor: { id: "a", name: "<script>unsafe</script>" } }]} />
    );
    expect(html).toContain("کاربر اول");
    expect(html).toContain("پشتیبان");
    expect(html).toContain('dateTime="2026-12-10T10:00:00Z"');
    expect(html).not.toContain("<script>");
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("برداشته شد");
    expect(html).toContain("افزوده شد");
  });
  it("does not invent a before value for legacy audit records", () => {
    expect(auditDifferences({ ...event, before_known: false })).toEqual([]);
    expect(renderToStaticMarkup(<AccessAuditRows events={[{ ...event, before_known: false }]} />)).toContain(
      "مقدار پیش از تغییر"
    );
  });
});
