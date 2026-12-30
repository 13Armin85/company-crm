import { WORK_STATUS_UI, WORK_STATUS_LABELS } from "../work-statuses";
import { createContext, memo, useContext, useEffect, useMemo, useRef, useState } from "react";
import { BulkTicketActions } from "../ticket/bulk-actions";
import type { ReactNode } from "react";
import { TicketDeadlineBadge } from "../ticket/deadline-badge";
import { formatClockTime, TicketCountdown } from "../ticket/countdown";
import { ticketEndAt } from "../ticket/model";
import { Link } from "react-router";
import { IdentifierBadge, SearchableSelect } from "@plane/ui";
import { CalendarDays, Check, Circle, Folder, UserRound } from "lucide-react";
import { Avatar, IssueActionsMenu, PriorityBadge, StatusBadge } from "../components";
import type { Issue, Project, Status } from "../types";
import { issueReference } from "../identifiers";
import { persianDate } from "../utils";
import { statusDisplayFa } from "../issue-status";
import { SurfaceTable } from "./surface";
import { useCurrentUser, useStates, useUpdateIssueStatus, useWorkspaceAccess } from "../api";
import { useUIStore } from "../store";
import { canChangeIssueStatus } from "../task-access";
import { ChoiceLabelsContext } from "../choice-label-context";
import { downloadWorkTable } from "./work-table-export";
import type { TableParams } from "../table-query";
import { durationLabel } from "../ticket/duration";
import { issueRecipients } from "../api/work-recipients";
import { AutoScrollText } from "../auto-scroll-text";
import { UnreadNoteDot, useWorkNoteStatus, tableAccessScope } from "./note-read-state";

const semanticStatus = WORK_STATUS_UI;

const WorkStatusAccess = createContext<{ userId?: string; can: (code: string) => boolean } | null>(null);

export function WorkStatus(props: { issue: Issue; readOnly: boolean }) {
  const access = useContext(WorkStatusAccess);
  return access ? <LazyWorkStatus {...props} access={access} /> : <StandaloneWorkStatus {...props} />;
}
function StandaloneWorkStatus(props: { issue: Issue; readOnly: boolean }) {
  const user = useCurrentUser(),
    access = useWorkspaceAccess();
  return (
    <LazyWorkStatus {...props} access={{ userId: user.data?.id, can: (code) => access.data?.can(code) === true }} />
  );
}
function LazyWorkStatus({
  issue,
  readOnly,
  access,
}: {
  issue: Issue;
  readOnly: boolean;
  access: { userId?: string; can: (code: string) => boolean };
}) {
  const [editing, setEditing] = useState(false);
  const source = issue.scope === "project" ? "state_id" : "status";
  if (issue.hiddenFields?.some((field) => [source, "work_status"].includes(field))) return null;
  const editable =
    !readOnly &&
    !issue.readonlyFields?.some((field) => [source, "work_status"].includes(field)) &&
    canChangeIssueStatus(issue, access.userId, access.can);
  if (editing && editable)
    return (
      <div
        role="group"
        aria-label="ویرایش وضعیت"
        onKeyDown={(event) => {
          if (event.key === "Escape") setEditing(false);
        }}
        onBlur={(event) => {
          if (
            !event.currentTarget.contains(event.relatedTarget) &&
            !(event.relatedTarget as HTMLElement | null)?.closest('[role="listbox"]')
          )
            setEditing(false);
        }}
      >
        <WorkStatusEditor issue={issue} readOnly={readOnly} onComplete={() => setEditing(false)} />
      </div>
    );
  const badge = (
    <StatusBadge status={issue.status} code={issue.statusCode} label={issue.statusLabel} color={issue.statusColor} />
  );
  return editable ? (
    <button
      type="button"
      className="work-status-lazy-trigger"
      aria-label={`تغییر وضعیت ${issue.name}`}
      onClick={() => setEditing(true)}
    >
      {badge}
    </button>
  ) : (
    badge
  );
}
function WorkStatusEditor({
  issue,
  readOnly,
  onComplete,
}: {
  issue: Issue;
  readOnly: boolean;
  onComplete: () => void;
}) {
  const editor = useRef<HTMLDivElement>(null);
  useEffect(() => {
    editor.current?.querySelector<HTMLInputElement>("input")?.focus();
  }, []);
  const { data: user } = useCurrentUser(),
    { data: access } = useWorkspaceAccess();
  const choices = useContext(ChoiceLabelsContext);
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const update = useUpdateIssueStatus(slug);
  const states = useStates(
    issue.scope === "project" && !issue.statusOptions?.length ? issue.projectId : undefined,
    slug
  );
  const projectOptions = issue.statusOptions?.length
    ? issue.statusOptions
    : states.data?.map((state) => ({ id: state.id, title: state.name, status: state.status }));
  const source = issue.scope === "project" ? "state_id" : "status";
  if (issue.hiddenFields?.some((field) => [source, "work_status"].includes(field))) return null;
  const canChange =
    !readOnly &&
    !issue.readonlyFields?.some((field) => [source, "work_status"].includes(field)) &&
    canChangeIssueStatus(issue, user?.id, (permission) => access?.can(permission) === true);
  const options =
    issue.scope === "project"
      ? (projectOptions || []).map((option) => ({
          id: option.id,
          title: statusDisplayFa(option.title, option.status),
          status: option.status,
        }))
      : choices.task_status.length
        ? choices.task_status
            .filter((option) => !option.disabled)
            .map((option) => ({
              id: option.id,
              title: statusDisplayFa(option.title, semanticStatus[option.id] || "Todo"),
              status: semanticStatus[option.id] || ("Todo" as Status),
            }))
        : Object.entries(WORK_STATUS_LABELS).map(([id, title]) => ({ id, title, status: semanticStatus[id] }));
  const value = issue.stateId || issue.statusCode || issue.status;
  return canChange ? (
    <div ref={editor} className={`status status-${issue.status.replace(" ", "-").toLowerCase()} issue-status-control`}>
      <i aria-hidden="true" />
      <SearchableSelect
        label={`تغییر وضعیت ${issue.name}`}
        wrapOptions={false}
        value={value}
        disabled={update.isPending || (issue.scope === "project" && !options.length)}
        options={
          options.some((option) => option.id === value)
            ? options
            : [{ id: value, title: statusDisplayFa(issue.statusLabel, issue.status), disabled: true }, ...options]
        }
        onChange={(next) => {
          const selected = options.find((option) => option.id === next);
          if (selected && next !== value)
            update.mutate(
              {
                issue,
                status: selected.status,
                ...(selected.id !== selected.status ? { nativeValue: selected.id } : {}),
              },
              { onSuccess: onComplete }
            );
        }}
      />
    </div>
  ) : (
    <StatusBadge status={issue.status} code={issue.statusCode} label={issue.statusLabel} color={issue.statusColor} />
  );
}

export const WorkTable = memo(function WorkTable({
  issues: inputIssues,
  code = "ticket",
  readOnly = false,
  allowTransfer = false,
  project,
  personal = false,
  toolbar,
  exportParams,
}: {
  issues: Issue[];
  code?: "ticket" | "task";
  readOnly?: boolean;
  allowTransfer?: boolean;
  project?: Project;
  personal?: boolean;
  toolbar?: ReactNode;
  exportParams?: TableParams;
}) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const currentUser = useCurrentUser(),
    currentAccess = useWorkspaceAccess();
  const noteStatus = useWorkNoteStatus(inputIssues, slug, tableAccessScope(currentUser.data?.id, currentAccess.data));
  const issues = useMemo(
    () =>
      inputIssues.map((issue) => {
        const unread = noteStatus.data?.[issue.id];
        return unread === undefined || unread === issue.hasUnreadNotes ? issue : { ...issue, hasUnreadNotes: unread };
      }),
    [inputIssues, noteStatus.data]
  );
  const statusAccess = useMemo(
    () => ({
      userId: currentUser.data?.id,
      can: (permissionCode: string) => currentAccess.data?.can(permissionCode) === true,
    }),
    [currentUser.data?.id, currentAccess.data]
  );
  const issuesById = useMemo(() => new Map(issues.map((issue) => [issue.id, issue])), [issues]);
  const [selection, setSelection] = useState<{ page: string; ids: string[] }>({ page: "", ids: [] });
  const [bulkBusy, setBulkBusy] = useState(false);
  const page = issues.map((issue) => issue.id).join(",");
  const selected = selection.page === page ? selection.ids : [];
  const completeExport =
    exportParams || (project ? { view: "all", tab: "all", tabs: "unified", project_ids: [project.id] } : undefined);
  const cellContext = useMemo(
    () => ({ readOnly, personal, allowTransfer, project }),
    [readOnly, personal, allowTransfer, project]
  );
  const data = useMemo(
    () => ({
      version: cellContext,
      rows: issues,
      columns:
        readOnly && !issues.some((issue) => issue.ticketDate !== undefined)
          ? workNativeColumnsWithoutTicketDate
          : workNativeColumns,
      render: (id: string, field: string) => {
        const issue = issuesById.get(id);
        return issue ? (
          <WorkCell
            issue={issue}
            field={field}
            readOnly={readOnly}
            personal={personal}
            allowTransfer={allowTransfer}
            project={project}
          />
        ) : null;
      },
      text: (id: string, field: string) => {
        const issue = issuesById.get(id);
        return issue ? workCellText(issue, field) : "";
      },
      rowClassName: (id: string) => {
        const issue = issuesById.get(id);
        return issue
          ? `${personal ? "personal-work-row " : ""}work-list-row state-${issue.status.replaceAll(" ", "-").toLowerCase()}`
          : undefined;
      },
      cellClassName: (_id: string, field: string) =>
        field === "native:عملیات"
          ? "surface-work-actions"
          : personal && field === "native:عنوان کار"
            ? "personal-work-name"
            : undefined,
    }),
    [issues, issuesById, readOnly, personal, allowTransfer, project, cellContext]
  );
  return (
    <WorkStatusAccess.Provider value={statusAccess}>
      <SurfaceTable
        data={data}
        code={code}
        selection={
          readOnly
            ? undefined
            : {
                ids: selected,
                onChange: (ids) => setSelection({ page, ids }),
                disabled: bulkBusy,
                limit: 50,
                label: (id) => issuesById.get(id)?.name || "کار",
              }
        }
        toolbar={
          <div className="work-table-bulk-and-query">
            {!readOnly && (
              <BulkTicketActions
                ids={selected}
                onBusyChange={setBulkBusy}
                onClear={() => setSelection((current) => (current.page === page ? { page, ids: [] } : current))}
              />
            )}
            {toolbar}
          </div>
        }
        renderFieldCell={(id, field) => {
          if (!["state_id", "status", "work_status"].includes(field.binding.source || "")) return undefined;
          const issue = issuesById.get(id);
          return issue ? <WorkStatus issue={issue} readOnly={readOnly || Boolean(field.config.readonly)} /> : undefined;
        }}
        onExport={
          completeExport ? (options) => downloadWorkTable(slug, completeExport, options, !exportParams) : undefined
        }
        className={`surface-work-table${personal ? " personal-work-table" : ""}`}
        aria-label="فهرست کارها"
      ></SurfaceTable>
    </WorkStatusAccess.Provider>
  );
});

const workNativeColumns = [
  { field: "native:عنوان کار", title: "عنوان کار" },
  { field: "native:شناسه", title: "شناسه" },
  { field: "native:پروژه", title: "پروژه" },
  { field: "native:دسته\u200cبندی تیکت", title: "دسته\u200cبندی تیکت" },
  { field: "native:وضعیت", title: "وضعیت" },
  { field: "native:اولویت", title: "اولویت" },
  { field: "native:مهلت انجام", title: "مهلت انجام" },
  { field: "native:زمان انجام", title: "زمان انجام" },
  { field: "native:تاریخ پایان تیکت", title: "تاریخ پایان تیکت" },
  { field: "native:تاریخ ایجاد تیکت", title: "تاریخ ایجاد تیکت" },
  { field: "native:مسئول", title: "مسئول" },
  { field: "native:ایجادکنندهٔ تیکت", title: "ایجادکنندهٔ تیکت" },
  { field: "native:تاریخ تیکت", title: "تاریخ تیکت" },
  { field: "native:عملیات", title: "عملیات" },
];
const workNativeColumnsWithoutTicketDate = workNativeColumns.filter((column) => column.field !== "native:تاریخ تیکت");

const WorkCell = memo(function WorkCell({
  issue,
  field,
  readOnly,
  allowTransfer,
  project,
}: {
  issue: Issue;
  field: string;
  readOnly: boolean;
  personal: boolean;
  allowTransfer: boolean;
  project?: Project;
}) {
  const end = field === "native:تاریخ پایان تیکت" ? ticketEndAt(issue.deadline) : undefined;
  const recipients = field === "native:مسئول" ? issueRecipients(issue) : [];
  switch (field) {
    case "native:عنوان کار":
      return (
        <>
          <div className="personal-work-title-wrap">
            <UnreadNoteDot unread={issue.hasUnreadNotes} />
            <span className="personal-work-marker" aria-hidden="true">
              {issue.status === "Done" ? <Check size={17} /> : <Circle size={17} />}
            </span>
            <div>
              {readOnly ? (
                <strong className="surface-work-title">{issue.name}</strong>
              ) : (
                <Link
                  className="surface-work-title"
                  to={`/edit/${issue.scope === "workspace" ? "task" : "ticket"}/${issue.id}`}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {issue.name}
                </Link>
              )}
              {issue.recordedAfterWork && <small className="ticket-work-label">ثبت پس‌از انجام</small>}
              <TicketDeadlineBadge badge={issue.deadline ?? undefined} />
              <small className="surface-work-sender">
                <UserRound size={12} aria-hidden="true" />
                <span className="crm-truncate">فرستنده: {issue.sender?.displayName || "نامشخص"}</span>
              </small>
            </div>
          </div>
        </>
      );
    case "native:شناسه":
      return (
        <>
          <IdentifierBadge value={issueReference(issue)} label="شناسه کار" />
        </>
      );
    case "native:پروژه":
      return (
        <>
          <span className="personal-work-project">
            <Folder size={14} aria-hidden="true" />
            <span className="crm-truncate">
              {issue.projectName || (issue.scope === "workspace" ? "خارج از پروژه" : issue.projectIdentifier)}
            </span>
          </span>
        </>
      );
    case "native:تاریخ تیکت":
      return issue.ticketDate
        ? persianDate(issue.ticketDate, { year: "numeric" })
        : issue.ticketDate === null
          ? "تاریخ ثبت نشده"
          : "";
    case "native:دسته‌بندی تیکت":
      return (
        <>
          <span className="crm-truncate">{issue.ticketType?.title || "بدون دسته‌بندی"}</span>
        </>
      );
    case "native:وضعیت":
      return (
        <>
          <WorkStatus issue={issue} readOnly={readOnly} />
        </>
      );
    case "native:اولویت":
      return (
        <>
          {!issue.hiddenFields?.includes("priority") && (
            <PriorityBadge priority={issue.priority} code={issue.priorityCode} />
          )}
        </>
      );
    case "native:مهلت انجام":
      return (
        <>
          <span className={`personal-work-due${!issue.dueDate ? " no-date" : ""}`}>
            <CalendarDays size={14} aria-hidden="true" />
            {issue.deadline?.clock_target || issue.deadline?.started_at ? (
              <TicketCountdown
                clock={issue.deadline.clock}
                target={issue.deadline.clock_target}
                started={issue.deadline.clock_started_at ?? issue.deadline.started_at}
                stopped={issue.deadline.stopped_at}
                active={["running", "near_due", "overdue"].includes(issue.deadline.state)}
                paused={issue.deadline.state === "paused"}
              />
            ) : issue.deadline?.target_minutes ? (
              `${durationLabel(issue.deadline.target_minutes)} · پس از شروع`
            ) : (
              "تعیین نشده"
            )}
          </span>
        </>
      );
    case "native:زمان انجام":
      return issue.deadline?.work_clock ? <TicketCountdown clock={issue.deadline.work_clock} /> : "—";
    case "native:تاریخ پایان تیکت":
      return (
        <>
          {end ? (
            <time
              dateTime={end}
              data-tooltip={`از ${persianDate(issue.deadline?.started_at || undefined, { year: "numeric", hour: "2-digit", minute: "2-digit" })} تا ${persianDate(end, { year: "numeric", hour: "2-digit", minute: "2-digit" })}`}
            >
              {persianDate(end, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
            </time>
          ) : (
            <span className="ticket-muted">پس از شروع و تعیین مهلت</span>
          )}
        </>
      );
    case "native:تاریخ ایجاد تیکت":
      return (
        <>
          <time dateTime={issue.createdAt}>
            {persianDate(issue.createdAt, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
          </time>
        </>
      );
    case "native:مسئول":
      return (
        <>
          <div className="surface-work-assignee">
            <Avatar member={recipients[0]} size="sm" />
            {recipients.length ? (
              <AutoScrollText title={recipients.map((recipient) => recipient.displayName).join("، ")}>
                {recipients.map((recipient) => recipient.displayName).join("، ")}
              </AutoScrollText>
            ) : (
              <span className="ticket-pill ticket-pill-warning">بدون مسئول</span>
            )}
          </div>
        </>
      );
    case "native:ایجادکنندهٔ تیکت":
      return (
        <>
          <div className="surface-work-assignee">
            <Avatar member={issue.sender} size="sm" />
            <span>{issue.sender?.displayName || "نامشخص"}</span>
          </div>
        </>
      );
    case "native:عملیات":
      return (
        <>
          <IssueActionsMenu
            issue={issue}
            readOnly={readOnly}
            allowTransfer={allowTransfer}
            project={project}
            showStatus={false}
          />
        </>
      );
    default:
      return null;
  }
});

function workCellText(issue: Issue, field: string) {
  switch (field) {
    case "native:عنوان کار":
      return `${issue.name} فرستنده: ${issue.sender?.displayName || "نامشخص"}`;
    case "native:شناسه":
      return issueReference(issue);
    case "native:پروژه":
      return issue.projectName || (issue.scope === "workspace" ? "خارج از پروژه" : issue.projectIdentifier);
    case "native:تاریخ تیکت":
      return issue.ticketDate
        ? persianDate(issue.ticketDate, { year: "numeric" })
        : issue.ticketDate === null
          ? "تاریخ ثبت نشده"
          : "";
    case "native:دسته‌بندی تیکت":
      return issue.ticketType?.title || "بدون دسته‌بندی";
    case "native:وضعیت":
      return statusDisplayFa(issue.statusLabel, issue.status);
    case "native:اولویت":
      return { Urgent: "فوری", High: "زیاد", Medium: "متوسط", Low: "کم", None: "بدون اولویت" }[issue.priority];
    case "native:مسئول":
      return (
        issueRecipients(issue)
          .map((person) => person.displayName)
          .join("، ") || "بدون مسئول"
      );
    case "native:ایجادکنندهٔ تیکت":
      return issue.sender?.displayName || "نامشخص";
    case "native:تاریخ ایجاد تیکت":
      return persianDate(issue.createdAt, { year: "numeric", hour: "2-digit", minute: "2-digit" });
    case "native:تاریخ پایان تیکت":
      return persianDate(ticketEndAt(issue.deadline) || undefined, {
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    case "native:مهلت انجام":
      return issue.deadline?.target_minutes ? durationLabel(issue.deadline.target_minutes) : "تعیین نشده";
    case "native:زمان انجام":
      return issue.deadline?.work_clock ? formatClockTime(issue.deadline.work_clock.seconds) : "—";
    default:
      return "";
  }
}
