import { renderToStaticMarkup } from "react-dom/server";
import { Menu, MenuItems } from "@headlessui/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { RoleActionItems } from "./roles";
import type { OrganizationRole } from "../types";

const role: OrganizationRole = { id: "role", name: "پشتیبان", description: "", isActive: true, permissionIds: [] };
const render = (
  values: Partial<OrganizationRole> = {},
  allowed = ["Role.Edit", "Role.Disable", "Role.Delete"],
  busy = false
) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <Menu>
        <MenuItems static>
          <RoleActionItems
            role={{ ...role, ...values }}
            can={(code) => allowed.includes(code)}
            busy={busy}
            onEdit={vi.fn()}
            onToggle={vi.fn()}
            onDelete={vi.fn()}
          />
        </MenuItems>
      </Menu>
    </MemoryRouter>
  );
describe("organizational role actions", () => {
  it("keeps permissions reachable from the compact menu for readers and editors", () => {
    expect(render({}, ["Role.View"])).toContain("مشاهده مجوزها");
    expect(render({}, ["Role.Permission.Assign"])).toContain("مدیریت مجوزها");
  });
  it("keeps metadata editing, activation and deletion available in the compact menu", () => {
    const html = render();
    for (const label of ["ویرایش اطلاعات", "غیرفعال کردن", "حذف نقش"]) expect(html).toContain(label);
    expect(render({ isActive: false })).toContain("فعال کردن");
  });
  it("protects system roles and respects each action's permission", () => {
    expect(render({ systemKey: "admin" })).not.toContain("حذف نقش");
    const html = render({}, ["Role.Edit"]);
    expect(html).toContain("ویرایش اطلاعات");
    expect(html).not.toContain("غیرفعال کردن");
    expect(html).not.toContain("حذف نقش");
    expect(render({}, [])).not.toContain("<button");
  });
  it("disables mutation actions while a role request is pending", () => {
    expect(render({}, undefined, true).match(/disabled=""/g)).toHaveLength(3);
  });
});
