/** Ticket page header and tabs (section 6.2):
 * «شماره · عنوان [وضعیت ▾] [ارجاع] [⋯]», «نوع · اولویت · مشتری · پروژه · ثبت‌کننده»,
 * tabs «سابقه | ارجاع‌ها | مرتبط‌ها | زیرتیکت‌ها». */
import type { ReactNode } from "react";
import { Link } from "react-router";
import { Popover, PopoverButton, PopoverPanel } from "@headlessui/react";
import { MoreHorizontal, Pencil, Share2 } from "lucide-react";
import { useChangeTicketStatus, useReclaimTicket } from "../api/ticket";
import type { TicketCard } from "../api/ticket";
import { PRIORITY_LABELS } from "./model";
import { stateNameFa } from "../issue-status";
import { Button } from "../components";

export type HeaderAction = "refer" | "refer_with_deadline" | "contact" | "parent" | "target" | "extension" | "delay";

function ReclaimButton({ id }: { id: string }) {
  const mutation = useReclaimTicket(id);
  return (
    <button
      type="button"
      className="button button-secondary"
      disabled={mutation.isPending}
      onClick={() => mutation.mutate({})}
    >
      پس گرفتن تیکت
    </button>
  );
}

export type TicketMenuAction = {
  label: string;
  onClick: () => void;
  danger?: boolean;
  disabled?: boolean;
  why?: string;
};

export function TicketHeader({
  card,
  onAction,
  onEdit,
  extraActions = [],
  extraFacts = [],
  page = false,
}: {
  card: TicketCard;
  onAction: (action: HeaderAction) => void;
  onEdit?: () => void;
  extraActions?: TicketMenuAction[];
  extraFacts?: [string, ReactNode][];
  page?: boolean;
}) {
  const d = card.details;
  const status = card.status;
  const change = useChangeTicketStatus(card.id);
  const facts: [string, ReactNode][] = [
    ...extraFacts,
    ["نوع", d.type || (page ? null : "—")],
    [
      "اولویت",
      <span
        key="priority"
        className={`ticket-priority${d.priority === "urgent" || d.priority === "high" ? " is-important" : ""}`}
      >
        {PRIORITY_LABELS[d.priority] || d.priority || "—"}
      </span>,
    ],
    [
      "مشتری",
      d.customers?.length
        ? d.customers.map((row, index) => (
            <span key={row.id}>
              {index > 0 && "، "}
              <Link to={`/entities/${row.entity || "customer"}/${row.id}`}>{row.title}</Link>
            </span>
          ))
        : page
          ? null
          : "—",
    ],
    ["پروژه", d.project || "بدون پروژه"],
    ["ثبت‌کننده", d.creator || (page ? null : "—")],
  ];
  const menu: [HeaderAction, string, boolean][] = [
    [
      "refer_with_deadline",
      "انتخاب مهلت و ارجاع",
      card.can.refer &&
        card.can.refer_with_deadline === true &&
        (!card.active_referral || card.can.replace_referral === true),
    ],
    ["contact", "حل در تماس", !card.read_only && card.can.contact],
  ];
  const Heading = page ? "h1" : "h2";
  return (
    <header className="ticket-header">
      <div className="ticket-header-top">
        <div className="ticket-heading">
          {card.number && <span className="ticket-header-number">{card.number}</span>}
          <Heading className="ticket-header-title">{card.title}</Heading>
        </div>
        <div className="ticket-header-actions">
          {status && !status.hidden_in_form && (
            <label className={`ticket-status-select is-${status.category}`}>
              <span className="sr-only">وضعیت</span>
              <select
                aria-label="وضعیت"
                aria-describedby={!status.can_change ? `status-why-${card.id}` : undefined}
                value={status.current ?? ""}
                disabled={!status.can_change || change.isPending}
                onChange={(event) =>
                  status.field &&
                  change.mutate({ field: status.field, value: event.target.value, revision: card.revision })
                }
              >
                {status.options.map((option) => (
                  <option key={option.id} value={option.id}>
                    {stateNameFa(option.title)}
                  </option>
                ))}
              </select>
              {!status.can_change && (
                <small id={`status-why-${card.id}`} className="ticket-why">
                  {status.why}
                </small>
              )}
            </label>
          )}
          {card.can.refer && (!card.active_referral || card.can.replace_referral) && (
            <Button icon={Share2} onClick={() => onAction("refer")}>
              ارجاع
            </Button>
          )}
          {card.can.reclaim && <ReclaimButton id={card.id} />}
          {onEdit && (
            <Button icon={Pencil} variant="secondary" onClick={onEdit}>
              ویرایش
            </Button>
          )}
          {(extraActions.length > 0 || menu.some(([, , enabled]) => enabled)) && (
            <Popover className="issue-actions">
              {({ close }) => (
                <>
                  <PopoverButton className="plain-icon" aria-label="اقدام‌های دیگر تیکت" aria-haspopup="menu">
                    <MoreHorizontal size={18} />
                  </PopoverButton>
                  <PopoverPanel
                    className="action-menu issue-action-menu"
                    role="menu"
                    anchor={{ to: "bottom end", gap: 6, padding: 12 }}
                    modal={false}
                    portal
                    dir="rtl"
                  >
                    {menu
                      .filter(([, , enabled]) => enabled)
                      .map(([action, label]) => (
                        <button
                          key={action}
                          type="button"
                          role="menuitem"
                          className="issue-action-item"
                          onClick={() => {
                            onAction(action);
                            close();
                          }}
                        >
                          {label}
                        </button>
                      ))}
                    {extraActions.map(({ label, onClick, danger, disabled, why }) => (
                      <button
                        key={label}
                        type="button"
                        role="menuitem"
                        disabled={disabled}
                        className={`issue-action-item${danger ? " danger-action" : ""}`}
                        onClick={() => {
                          close();
                          onClick();
                        }}
                      >
                        {label}
                        {disabled && why && <small>{why}</small>}
                      </button>
                    ))}
                  </PopoverPanel>
                </>
              )}
            </Popover>
          )}
        </div>
      </div>
      {!card.read_only && !card.can.refer && (
        <small id={`refer-why-${card.id}`} className="sr-only">
          فقط مسئول یا مدیر دارای مجوز ارجاع می‌تواند ارجاع دهد.
        </small>
      )}
      <dl className="ticket-header-facts">
        {facts
          .filter(([, value]) => value !== null)
          .map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
      </dl>
    </header>
  );
}

export type TicketTab = "history" | "portal" | "referrals" | "related" | "children" | "workflow" | "notes";

export function TicketTabs({
  active,
  onChange,
  counts,
  extraTabs = [],
  prefix = "ticket",
}: {
  active: TicketTab;
  onChange: (tab: TicketTab) => void;
  counts: Partial<Record<TicketTab, number>>;
  extraTabs?: [TicketTab, string][];
  prefix?: string;
}) {
  const tabs: [TicketTab, string][] = [
    ["history", "سابقه"],
    ["portal", "مکاتبات"],
    ["referrals", "ارجاع‌ها"],
    ["related", "مرتبط‌ها"],
    ["children", "زیرتیکت‌ها"],
    ...extraTabs,
  ];
  return (
    <div className="ticket-tabs" role="tablist" aria-label="بخش‌های تیکت">
      {tabs.map(([id, label]) => (
        <button
          key={id}
          type="button"
          role="tab"
          id={`${prefix}-tab-${id}`}
          aria-selected={active === id}
          aria-controls={`${prefix}-tabpanel-${id}`}
          tabIndex={active === id ? 0 : -1}
          className={`ticket-tab ${active === id ? "is-active" : ""}`}
          onClick={() => onChange(id)}
          onKeyDown={(event) => {
            const index = tabs.findIndex(([key]) => key === id);
            const step = event.key === "ArrowLeft" ? 1 : event.key === "ArrowRight" ? -1 : 0;
            const next =
              event.key === "Home"
                ? 0
                : event.key === "End"
                  ? tabs.length - 1
                  : step
                    ? (index + step + tabs.length) % tabs.length
                    : null;
            if (next === null) return;
            event.preventDefault();
            const target = tabs[next][0];
            onChange(target);
            document.getElementById(`${prefix}-tab-${target}`)?.focus();
          }}
        >
          {label}
          {counts[id] !== undefined && <span className="ticket-chip-count">{counts[id]}</span>}
        </button>
      ))}
    </div>
  );
}
