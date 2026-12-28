import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Issue } from "./types";
import type { TicketCard } from "./api/ticket";

const state = vi.hoisted(() => ({
  cardCalls: 0,
  allowed: true,
  pending: false,
  card: undefined as TicketCard | undefined,
  cardError: false,
  targetAllowed: true,
}));
vi.mock("./api/ticket", () => ({
  useTicketCard: () => {
    state.cardCalls++;
    return { data: state.card, isError: state.cardError };
  },
}));
vi.mock("./api", async (original) => ({
  ...(await original<object>()),
  useCurrentUser: () => ({ data: { id: "owner" } }),
  useWorkspaceAccess: () => ({
    data: { can: (code: string) => state.allowed && (code !== "Ticket.TargetSet" || state.targetAllowed) },
  }),
  useUpdateIssueStatus: () => ({ isPending: state.pending, mutate: vi.fn() }),
}));
vi.mock("@headlessui/react", async (original) => ({
  ...(await original<object>()),
  Popover: ({ children }: { children: ReactNode | ((props: { close: () => void }) => ReactNode) }) => (
    <div>{typeof children === "function" ? children({ close: () => {} }) : children}</div>
  ),
  PopoverButton: ({ children, ...props }: { children: ReactNode }) => <button {...props}>{children}</button>,
  PopoverPanel: ({ children }: { children: ReactNode }) => <div role="menu">{children}</div>,
  ComboboxOptions: ({
    anchor,
    portal,
    className,
  }: {
    anchor?: { to: string };
    portal?: boolean;
    className: string;
  }) => <div role="listbox" data-placement={anchor?.to} data-portal={portal} className={className} />,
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
    state.cardCalls = 0;
    state.allowed = true;
    state.pending = false;
    state.card = undefined;
    state.cardError = false;
    state.targetAllowed = true;
  });
  it("renders cached page capabilities immediately without reading a ticket card on repeated opens", () => {
    const referralAccess = {
      refer: true,
      refer_with_deadline: true,
      replace_referral: true,
      has_pending_referral: false,
    };
    state.cardError = true;
    for (let index = 0; index < 3; index++) expect(render({ referralAccess })).toContain("انتخاب مهلت و ارجاع");
    expect(state.cardCalls).toBe(0);
    expect(render({ referralAccess: { ...referralAccess, refer: false } })).not.toContain("انتخاب مهلت و ارجاع");
    expect(
      render({ referralAccess: { ...referralAccess, has_pending_referral: true, replace_referral: false } })
    ).not.toContain("انتخاب مهلت و ارجاع");
    expect(render({ referralAccess }, { readOnly: true })).not.toContain("انتخاب مهلت و ارجاع");
    expect(state.cardCalls).toBe(0);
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
  it("places the status options in a separate positioned layer above the trigger", () => {
    const html = render();
    expect(html).toContain('role="listbox" data-placement="top start" data-portal="true"');
    expect(html).toContain("issue-status-options positioned-action-menu");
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
  it("offers deadline and referral for a server-authorized unit manager who is not the recipient", () => {
    state.card = {
      read_only: false,
      active_referral: { id: "existing-referral" },
      can: { refer: true, refer_with_deadline: true, replace_referral: true },
    } as TicketCard;
    expect(render({ assignee: { id: "another-user" } as Issue["assignee"] })).toContain("انتخاب مهلت و ارجاع");
  });
  it("uses the action capability independently of general record editing access", () => {
    state.card = { read_only: false, can: { refer: true, refer_with_deadline: false } } as TicketCard;
    expect(render()).not.toContain("انتخاب مهلت و ارجاع");
    state.card.can.refer_with_deadline = true;
    state.card.read_only = true;
    expect(render()).toContain("انتخاب مهلت و ارجاع");
    state.card.read_only = false;
    state.card.can.refer = false;
    expect(render()).not.toContain("انتخاب مهلت و ارجاع");
  });
  it("hides the action on failed checks, read-only surfaces or a revoked server capability", () => {
    state.card = { read_only: false, can: { refer: true, refer_with_deadline: true } } as TicketCard;
    state.cardError = true;
    expect(render()).not.toContain("انتخاب مهلت و ارجاع");
    state.cardError = false;
    expect(render({}, { readOnly: true })).not.toContain("انتخاب مهلت و ارجاع");
    state.targetAllowed = false;
    state.allowed = false;
    expect(render({ assignee: { id: "another-user" } as Issue["assignee"] })).toContain("انتخاب مهلت و ارجاع");
    state.card.can.refer_with_deadline = false;
    expect(render()).not.toContain("انتخاب مهلت و ارجاع");
  });
});
