import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Issue } from "./types";

const state = vi.hoisted(() => ({ allowed: true, pending: false }));
vi.mock("./api", async (original) => ({
  ...(await original<object>()),
  useCurrentUser: () => ({ data: { id: "owner" } }),
  useWorkspaceAccess: () => ({ data: { can: () => state.allowed } }),
  useUpdateIssueStatus: () => ({ isPending: state.pending, mutate: vi.fn() }),
}));
vi.mock("@headlessui/react", async (original) => ({
  ...(await original<object>()),
  Popover: ({ children }: { children: ReactNode | ((props: { close: () => void }) => ReactNode) }) => (
    <div>{typeof children === "function" ? children({ close: () => {} }) : children}</div>
  ),
  PopoverButton: ({ children, ...props }: { children: ReactNode }) => <button {...props}>{children}</button>,
  PopoverPanel: ({ children }: { children: ReactNode }) => <div role="menu">{children}</div>,
}));
import { IssueActionsMenu } from "./components/issue-row";

const issue = {
  id: "ticket",
  name: "کار",
  scope: "project",
  projectIdentifier: "CRM",
  sequenceId: 1,
  status: "In Progress",
  stateId: "testing",
  statusLabel: "در حال تست",
  assignee: { id: "owner" },
  statusOptions: [
    { id: "testing", title: "در حال تست", status: "In Progress" },
    { id: "done", title: "انجام شده", status: "Done" },
  ],
} as Issue;
const render = (values: Partial<Issue> = {}, options: { readOnly?: boolean; showStatus?: boolean } = {}) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <IssueActionsMenu issue={{ ...issue, ...values }} {...options} />
    </MemoryRouter>
  );

describe("compact status picker in row and kanban menus", () => {
  beforeEach(() => {
    state.allowed = true;
    state.pending = false;
  });
  it("uses one searchable dropdown and retains the exact current status", () => {
    const html = render();
    expect(html.match(/role="combobox"/g)).toHaveLength(1);
    expect(html).toContain('aria-label="وضعیت تیکت"');
    expect(html).toContain('value="در حال تست"');
    expect(html).not.toContain('role="menuitemradio"');
    expect(html).not.toContain("issue-action-statuses");
    expect(html).toContain("ویرایش و جزئیات فرم");
  });
  it("does not offer a status mutation in read-only, locked, unauthorized or duplicate table menus", () => {
    expect(render({}, { readOnly: true })).not.toContain('role="combobox"');
    expect(render({ readonlyFields: ["work_status"] })).not.toContain('role="combobox"');
    expect(render({}, { showStatus: false })).not.toContain('role="combobox"');
    state.allowed = false;
    expect(render()).not.toContain('role="combobox"');
  });
  it("blocks repeated choices while saving", () => {
    state.pending = true;
    expect(render()).toMatch(/<input[^>]*disabled/);
  });
});
