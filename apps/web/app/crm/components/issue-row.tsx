/** A work-item row with its inline actions menu. */
import { IdentifierBadge, SearchableSelect } from "@plane/ui";
import { Popover, PopoverButton, PopoverPanel } from "@headlessui/react";
import { useContext, useMemo, useState } from "react";
import { ChoiceLabelsContext } from "../choice-label-context";
import { Link, useNavigate } from "react-router";
import { CircleDot, Clock3, FileText, FolderKanban, Inbox, MoreHorizontal, Phone, Share2 } from "lucide-react";
import { TicketRowDialog } from "../ticket/row-dialogs";
import { WorkCompletionDialog, WorkCompletionMenuItem } from "../ticket/work-completion";
import { useTicketCard } from "../api/ticket";
import type { RowDialog } from "../ticket/row-dialogs";
import { useCurrentUser, useUpdateIssueStatus, useWorkspaceAccess } from "../api";
import { useUIStore } from "../store";
import type { Issue, Member, Project, Status } from "../types";
import { persianDate, statusFa } from "../utils";
import { stateNameFa, statusDisplayFa } from "../issue-status";
import { WORK_STATUS_LABELS, WORK_STATUS_UI } from "../work-statuses";
import { issueReference, matchesRecordSearch } from "../identifiers";
import { canChangeIssueStatus } from "../task-access";
import { usePositionedPanel } from "../use-positioned-panel";
import { Avatar, StatusBadge, PriorityBadge } from "./primitives";

export function IssueRow({
  issue,
  compact = false,
  table = false,
  readOnly = false,
  allowTransfer = false,
  project,
}: {
  issue: Issue;
  compact?: boolean;
  table?: boolean;
  readOnly?: boolean;
  allowTransfer?: boolean;
  project?: Project;
}) {
  const slug = useUIStore((state) => state.workspaceSlug) ?? "";
  const { data: access } = useWorkspaceAccess();
  const { data: currentUser } = useCurrentUser();
  const updateStatus = useUpdateIssueStatus(slug);
  const navigate = useNavigate();
  const canEdit = access?.can("Issue.Edit") === true;
  const ownsIssue = Boolean(currentUser?.id) && issue.assignee?.id === currentUser?.id;
  const canChangeStatus = !readOnly && access?.can("Issue.Status.Edit") === true && (canEdit || ownsIssue);
  const statusOptions: Status[] = ["Todo", "In Progress", "Review", "Done", "Blocked"];

  return (
    <div className={`issue-row ${compact ? "is-compact" : ""} ${table ? "is-table" : ""}`}>
      <button
        className="issue-check"
        aria-label="تکمیل کار"
        disabled={!canChangeStatus || updateStatus.isPending || issue.status === "Done"}
        onClick={() => issue.status !== "Done" && updateStatus.mutate({ issue, status: "Done" })}
      >
        <CircleDot size={16} />
      </button>
      <button
        type="button"
        className={`issue-main issue-main-button ${issue.scope === "project" ? "is-clickable" : ""}`}
        disabled={readOnly || !issue.projectId}
        onClick={() => issue.projectId && navigate(`/projects/${issue.projectId}?tab=issues`)}
      >
        <strong>{issue.name}</strong>
        <span className="issue-people">
          فرستنده: {issue.sender?.displayName || "نامشخص"} · مسئول: {issue.assignee?.displayName || "بدون مسئول"}
        </span>
        {readOnly && issue.createdAt && <span className="issue-people">تاریخ ثبت: {persianDate(issue.createdAt)}</span>}
        {!table && (
          <span className="issue-code" dir="ltr">
            {issueReference(issue)}
          </span>
        )}
      </button>
      {table && (
        <span className="issue-project" dir="ltr">
          <IdentifierBadge value={issueReference(issue)} label="شناسه کار" />
        </span>
      )}
      {table && (
        <span
          className={`issue-context ${issue.scope === "workspace" ? "is-workspace" : "is-project"}`}
          title={issue.projectName || (issue.scope === "workspace" ? "این کار خارج از پروژه ثبت شده است" : undefined)}
        >
          {issue.scope === "workspace" ? <Inbox size={14} /> : <FolderKanban size={14} />}
          <span>{issue.projectName || (issue.scope === "workspace" ? "خارج از پروژه" : issue.projectIdentifier)}</span>
        </span>
      )}
      {canChangeStatus ? (
        <div
          className={`status status-${issue.status.replace(" ", "-").toLowerCase()} issue-status-control`}
          aria-busy={updateStatus.isPending}
        >
          <i aria-hidden="true" />
          <SearchableSelect
            label={`تغییر وضعیت ${issue.name}`}
            wrapOptions={false}
            value={issue.status}
            disabled={updateStatus.isPending}
            onChange={(value) => {
              const status = statusOptions.find((option) => option === value);
              if (status && status !== issue.status && !updateStatus.isPending) {
                updateStatus.mutate({ issue, status });
              }
            }}
            options={statusOptions.map((status) => ({ id: status, title: statusFa[status] }))}
          />
          {updateStatus.isPending && (
            <span className="sr-only" role="status">
              در حال ذخیره وضعیت کار…
            </span>
          )}
        </div>
      ) : (
        !issue.hiddenFields?.some((f) => f === "status" || f === "state_id") && (
          <StatusBadge
            status={issue.status}
            code={issue.statusCode}
            label={issue.statusLabel}
            color={issue.statusColor}
          />
        )
      )}
      {!issue.hiddenFields?.includes("priority") && (
        <PriorityBadge priority={issue.priority} code={issue.priorityCode} />
      )}
      <span className="issue-date">
        <Clock3 size={14} />
        {persianDate(issue.dueDate)}
      </span>
      <div className="issue-actions">
        <span className={table ? "issue-assignee" : ""}>
          <Avatar member={issue.assignee} size="sm" />
          {table && <span>{issue.assignee?.displayName || "بدون مسئول"}</span>}
        </span>
        <IssueActionsMenu
          issue={issue}
          readOnly={readOnly}
          allowTransfer={allowTransfer}
          project={project}
          statusMutation={updateStatus}
        />
      </div>
    </div>
  );
}

function ReferralMenuItems({ issue, onSelect }: { issue: Issue; onSelect: (kind: RowDialog) => void }) {
  if (issue.referralAccess) return <ReferralButtons issue={issue} access={issue.referralAccess} onSelect={onSelect} />;
  return <LegacyReferralMenuItems issue={issue} onSelect={onSelect} />;
}

/** Compatibility for non-table screens that do not return page capabilities. */
function LegacyReferralMenuItems({ issue, onSelect }: { issue: Issue; onSelect: (kind: RowDialog) => void }) {
  const issueId = issue.id;
  const { data: card, isError } = useTicketCard(issueId);
  if (!card || isError || !card.can.refer || (card.active_referral && !card.can.replace_referral)) return null;
  return <ReferralButtons issue={issue} access={card.can} onSelect={onSelect} />;
}

function ReferralButtons({
  issue,
  access,
  onSelect,
}: {
  issue: Issue;
  access: { refer: boolean; refer_with_deadline?: boolean; replace_referral?: boolean; has_pending_referral?: boolean };
  onSelect: (kind: RowDialog) => void;
}) {
  if (!access.refer || (access.has_pending_referral && !access.replace_referral)) return null;
  return (
    <>
      <button className="issue-action-item" role="menuitem" onClick={() => onSelect("refer")}>
        <Share2 size={15} aria-hidden="true" />
        {issue.assignee ? "ارجاع" : "ارجاع تیکت بدون مسئول"}
      </button>
      {access.refer_with_deadline && (
        <button className="issue-action-item" role="menuitem" onClick={() => onSelect("refer_with_deadline")}>
          <Clock3 size={15} aria-hidden="true" />
          انتخاب مهلت و ارجاع
        </button>
      )}
    </>
  );
}

export function IssueActionsMenu({
  issue,
  readOnly = false,
  statusMutation,
  showStatus = true,
}: {
  issue: Issue;
  project?: Project;
  readOnly?: boolean;
  allowTransfer?: boolean;
  transferMembers?: Member[];
  transferDisabled?: boolean;
  onAssigneeChange?: (issue: Issue, assigneeId: string) => void;
  transferPresentation?: "inline" | "menu";
  statusMutation?: ReturnType<typeof useUpdateIssueStatus>;
  /** Tables already show an editable status column, so their menu skips the duplicate list. */
  showStatus?: boolean;
}) {
  const slug = useUIStore((state) => state.workspaceSlug) ?? "";
  const actionPanelRef = usePositionedPanel();
  const statusOptionsRef = usePositionedPanel();
  const { data: access } = useWorkspaceAccess();
  const { data: currentUser } = useCurrentUser();
  const can = (code: string) => access?.can(code) === true;
  const ownStatusMutation = useUpdateIssueStatus(slug);
  const businessChoices = useContext(ChoiceLabelsContext);
  const updateStatus = statusMutation ?? ownStatusMutation;
  const protectedFields = new Set([...(issue.hiddenFields ?? []), ...(issue.readonlyFields ?? [])]);
  const canChangeStatus =
    !readOnly &&
    !protectedFields.has("work_status") &&
    !protectedFields.has(issue.scope === "project" ? "state_id" : "status") &&
    canChangeIssueStatus(issue, currentUser?.id, can);
  // Ticket 5: first-contact resolution and referral straight from the row (the server re-checks both).
  const [ticketDialog, setTicketDialog] = useState<RowDialog | null>(null);
  const ownsTicket =
    Boolean(currentUser?.id) && (issue.assignee?.id === currentUser?.id || issue.sender?.id === currentUser?.id);
  const canContact = !readOnly && issue.status !== "Done" && ownsTicket;
  const statusChoices =
    issue.scope === "project" && issue.statusOptions?.length
      ? issue.statusOptions.map((option) => ({ ...option, title: stateNameFa(option.title) }))
      : businessChoices.task_status.length
        ? businessChoices.task_status
            .filter((option) => !option.disabled)
            .map((option) => ({
              id: option.id,
              title: stateNameFa(option.title),
              status: WORK_STATUS_UI[option.id] || ("Todo" as Status),
            }))
        : Object.entries(WORK_STATUS_LABELS).map(([id, title]) => ({ id, title, status: WORK_STATUS_UI[id] }));
  const currentStatus = issue.stateId || issue.statusCode || issue.status;
  const [completion, setCompletion] = useState<"record" | "correct" | null>(null);
  return (
    <>
      {completion && (
        <WorkCompletionDialog id={issue.id} correct={completion === "correct"} onClose={() => setCompletion(null)} />
      )}
      {ticketDialog && <TicketRowDialog issueId={issue.id} kind={ticketDialog} onClose={() => setTicketDialog(null)} />}
      <Popover className="issue-actions" onPointerDown={(event) => event.stopPropagation()}>
        {({ close }) => (
          <>
            <PopoverButton className="plain-icon" aria-label="عملیات کار" aria-haspopup="menu">
              <MoreHorizontal size={16} />
            </PopoverButton>
            <PopoverPanel
              ref={actionPanelRef}
              className="action-menu issue-action-menu positioned-action-menu"
              role="menu"
              anchor={{ to: "bottom end", gap: 6, padding: 12 }}
              modal={false}
              portal
              dir="rtl"
            >
              <header className="issue-action-head">
                <strong title={issue.name}>{issue.name}</strong>
                <small dir="ltr">{issueReference(issue)}</small>
              </header>
              <Link
                className="issue-action-item"
                to={`/edit/${issue.scope === "project" ? "ticket" : "task"}/${issue.id}`}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => close()}
              >
                <FileText size={15} aria-hidden="true" />
                ویرایش و جزئیات فرم
              </Link>
              <WorkCompletionMenuItem
                id={issue.id}
                select={(correct) => {
                  setCompletion(correct ? "correct" : "record");
                  close();
                }}
              />
              {canContact && (
                <button
                  className="issue-action-item"
                  role="menuitem"
                  onClick={() => {
                    setTicketDialog("contact");
                    close();
                  }}
                >
                  <Phone size={15} aria-hidden="true" />
                  حل در تماس
                </button>
              )}
              {!readOnly && (
                <ReferralMenuItems
                  issue={issue}
                  onSelect={(kind) => {
                    setTicketDialog(kind);
                    close();
                  }}
                />
              )}
              {canChangeStatus && showStatus && (
                <section className="issue-action-section" aria-label="تغییر وضعیت">
                  <small>تغییر وضعیت</small>
                  <div className="issue-action-status-select">
                    <SearchableSelect
                      label="وضعیت تیکت"
                      value={currentStatus}
                      selectedLabel={statusDisplayFa(issue.statusLabel || issue.statusCode, issue.status)}
                      options={statusChoices}
                      disabled={updateStatus.isPending}
                      optionClassName="issue-status-options positioned-action-menu"
                      optionsPlacement="top start"
                      optionsRef={statusOptionsRef}
                      onChange={(value) => {
                        const selected = statusChoices.find((option) => option.id === value);
                        if (!selected || value === currentStatus) return;
                        updateStatus.mutate({
                          issue,
                          status: selected.status,
                          ...(selected.id !== selected.status ? { nativeValue: selected.id } : {}),
                        });
                        close();
                      }}
                    />
                  </div>
                </section>
              )}
            </PopoverPanel>
          </>
        )}
      </Popover>
    </>
  );
}

export function useFilteredIssues(issues: Issue[], query: string) {
  return useMemo(
    () => issues.filter((issue) => matchesRecordSearch(query, [issue.id, issue.name, issueReference(issue)])),
    [issues, query]
  );
}
