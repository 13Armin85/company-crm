import { WORK_STATUS_UI, WORK_STATUS_LABELS } from "../work-statuses";
import { memo, useContext, useMemo, useState } from "react";
import { BulkTicketActions } from "../ticket/bulk-actions";
import type { ReactNode } from "react";
import { TicketDeadlineBadge } from "../ticket/deadline-badge";
import { TicketCountdown } from "../ticket/countdown";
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

const semanticStatus = WORK_STATUS_UI;

export function WorkStatus({ issue, readOnly }: { issue: Issue; readOnly: boolean }) {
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
    <div className={`status status-${issue.status.replace(" ", "-").toLowerCase()} issue-status-control`}>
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
            update.mutate({
              issue,
              status: selected.status,
              ...(selected.id !== selected.status ? { nativeValue: selected.id } : {}),
            });
        }}
      />
    </div>
  ) : (
    <StatusBadge status={issue.status} code={issue.statusCode} label={issue.statusLabel} color={issue.statusColor} />
  );
}

export const WorkTable = memo(function WorkTable({
  issues,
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
  const issuesById = useMemo(() => new Map(issues.map((issue) => [issue.id, issue])), [issues]);
  const [selection, setSelection] = useState<{ page: string; ids: string[] }>({ page: "", ids: [] });
  const [bulkBusy, setBulkBusy] = useState(false);
  const page = issues.map((issue) => issue.id).join(",");
  const selected = selection.page === page ? selection.ids : [];
  const completeExport =
    exportParams || (project ? { view: "all", tab: "all", tabs: "unified", project_ids: [project.id] } : undefined);
  return (
    <SurfaceTable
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
    >
      <thead>
        <tr>
          <th scope="col">عنوان کار</th>
          <th scope="col">شناسه</th>
          <th scope="col">پروژه</th>
          <th scope="col">دسته‌بندی تیکت</th>
          <th scope="col">وضعیت</th>
          <th scope="col">اولویت</th>
          <th scope="col">مهلت انجام</th>
          <th scope="col">تاریخ پایان تیکت</th>
          <th scope="col">تاریخ ایجاد تیکت</th>
          <th scope="col">مسئول</th>
          <th scope="col">ایجادکنندهٔ تیکت</th>
          <th scope="col">عملیات</th>
        </tr>
      </thead>
      <tbody>
        {issues.map((issue) => {
          const end = ticketEndAt(issue.deadline);
          const recipients = issueRecipients(issue);
          return (
            <tr
              key={issue.id}
              className={`${personal ? "personal-work-row " : ""}work-list-row state-${issue.status.replaceAll(" ", "-").toLowerCase()}`}
            >
              <td className={personal ? "personal-work-name" : undefined}>
                <div className="personal-work-title-wrap">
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
                    <TicketDeadlineBadge badge={issue.deadline ?? undefined} />
                    <small className="surface-work-sender">
                      <UserRound size={12} aria-hidden="true" />
                      <span className="crm-truncate">فرستنده: {issue.sender?.displayName || "نامشخص"}</span>
                    </small>
                  </div>
                </div>
              </td>
              <td>
                <IdentifierBadge value={issueReference(issue)} label="شناسه کار" />
              </td>
              <td>
                <span className="personal-work-project">
                  <Folder size={14} aria-hidden="true" />
                  <span className="crm-truncate">
                    {issue.projectName || (issue.scope === "workspace" ? "خارج از پروژه" : issue.projectIdentifier)}
                  </span>
                </span>
              </td>
              <td>
                <span className="crm-truncate">{issue.ticketType?.title || "بدون دسته‌بندی"}</span>
              </td>
              <td>
                <WorkStatus issue={issue} readOnly={readOnly} />
              </td>
              <td>
                {!issue.hiddenFields?.includes("priority") && (
                  <PriorityBadge priority={issue.priority} code={issue.priorityCode} />
                )}
              </td>
              <td>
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
              </td>
              <td>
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
              </td>
              <td>
                <time dateTime={issue.createdAt}>
                  {persianDate(issue.createdAt, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
                </time>
              </td>
              <td>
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
              </td>
              <td>
                <div className="surface-work-assignee">
                  <Avatar member={issue.sender} size="sm" />
                  <span>{issue.sender?.displayName || "نامشخص"}</span>
                </div>
              </td>
              <td className="surface-work-actions">
                <IssueActionsMenu
                  issue={issue}
                  readOnly={readOnly}
                  allowTransfer={allowTransfer}
                  project={project}
                  showStatus={false}
                />
              </td>
            </tr>
          );
        })}
      </tbody>
    </SurfaceTable>
  );
});
