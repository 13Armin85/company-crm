import { useCurrentUser, useWorkspaceAccess } from "./api";
import { TicketDeadlineBadge } from "./ticket/deadline-badge";
import { CATEGORY_TITLES, UI_STATUS_CATEGORY, workCategory } from "./ticket/model";
import type { WorkCategoryId } from "./ticket/model";
import { canChangeIssueStatus } from "./task-access";
import { useState } from "react";
import type { CSSProperties } from "react";
import {
  DndContext,
  DragOverlay,
  PointerSensor,
  pointerWithin,
  rectIntersection,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import type { CollisionDetection, DragEndEvent, DragStartEvent, UniqueIdentifier } from "@dnd-kit/core";
import { GripVertical, Plus } from "lucide-react";
import { Avatar, IssueActionsMenu, PriorityBadge } from "./components";
import type { Issue, Member, Project, ProjectState, Status } from "./types";
import { statusFa, toFa } from "./utils";
import { WORK_STATUS_LABELS, WORK_STATUS_UI } from "./work-statuses";
import { KANBAN_STATUS_CODES, kanbanStatusCode } from "./kanban-statuses";
import type { KanbanStatusCode } from "./kanban-statuses";
import { UnreadNoteDot } from "./engine/note-read-state";

const STATUS_COLORS: Partial<Record<(typeof KANBAN_STATUS_CODES)[number], string>> = {
  queued: "#f59e0b",
  in_progress: "#3b82f6",
  done: "#10b981",
  merged: "#14b8a6",
  testing: "#8b5cf6",
  test_passed: "#059669",
  test_failed: "#dc2626",
  initial_review: "#6366f1",
};

export const ISSUE_STATUS_COLUMNS = KANBAN_STATUS_CODES.map((id) => ({
  id,
  color: STATUS_COLORS[id] ?? "#9ca3af",
}));

export const statusFromDropTarget = (id: UniqueIdentifier | undefined): Status | undefined =>
  ISSUE_STATUS_COLUMNS.some((column) => column.id === id) ? WORK_STATUS_UI[String(id)] : undefined;

/** Prefer the column under the pointer; fall back to overlap when the pointer sits between columns. */
export const kanbanCollision: CollisionDetection = (args) => {
  const hits = pointerWithin(args);
  return args.pointerCoordinates ? hits : rectIntersection(args);
};

const issueTitle = (id: UniqueIdentifier, issues: Issue[]) =>
  `«${issues.find((issue) => issue.id === id)?.name || "کار"}»`;
const columnTitle = (id: UniqueIdentifier | undefined, columns: { id: string; title: string }[]) =>
  `«${columns.find((column) => column.id === id)?.title || "ستون"}»`;

export const kanbanColumns = (
  states?: ProjectState[],
  statusCodes: readonly KanbanStatusCode[] = KANBAN_STATUS_CODES
) =>
  ISSUE_STATUS_COLUMNS.flatMap((column) => {
    if (!statusCodes.includes(column.id)) return [];
    const title = WORK_STATUS_LABELS[column.id];
    const state = states?.find((item) => kanbanStatusCode(item.semanticCode || item.name) === column.id);
    if (states?.length && !state) return [];
    const status = WORK_STATUS_UI[column.id];
    return [
      {
        id: state ? `state:${state.id}` : column.id,
        code: column.id,
        status,
        title,
        color: state?.color || column.color,
        stateId: state?.id,
        category: state
          ? workCategory({ group: state.group })
          : (UI_STATUS_CATEGORY[status] ?? ("todo" as WorkCategoryId)),
      },
    ];
  });

/** Match exact workflow states; broad UI categories also contain list-only statuses. */
export function matchesKanbanColumn(issue: Issue, column: ReturnType<typeof kanbanColumns>[number]) {
  if (column.stateId && issue.stateId === column.stateId) return true;
  const semantic = kanbanStatusCode(issue.statusCode);
  if (semantic) return semantic === column.code;
  if (issue.statusLabel) return kanbanStatusCode(issue.statusLabel) === column.code;
  if (column.stateId) return false;
  if (issue.scope === "workspace" && issue.statusCode) return issue.statusCode === column.code;
  return statusFa[issue.status] === column.title;
}

/** Columns grouped by ن۶ category, in board order (empty categories are left out). */
export const kanbanGroups = (columns: ReturnType<typeof kanbanColumns>) =>
  (Object.keys(CATEGORY_TITLES) as WorkCategoryId[])
    .map((category) => ({
      category,
      title: CATEGORY_TITLES[category],
      columns: columns.filter((column) => column.category === category),
    }))
    .filter((group) => group.columns.length > 0);

export function KanbanReference({ issue }: { issue: Pick<Issue, "workNumber" | "projectIdentifier" | "sequenceId"> }) {
  const number = issue.workNumber?.trim();
  return (
    <span dir="ltr" title={number ? "شماره تیکت" : "شناسه کار"}>
      {number || `${issue.projectIdentifier}-${toFa(issue.sequenceId)}`}
    </span>
  );
}

function KanbanCard({
  issue,
  project,
  transferPresentation,
  transferMembers,
  transferDisabled,
  onAssigneeChange,
  readOnly = false,
  allowTransfer = false,
}: {
  issue: Issue;
  project?: Project;
  transferPresentation: "inline" | "menu";
  transferMembers?: Member[];
  transferDisabled?: boolean;
  onAssigneeChange?: (issue: Issue, assigneeId: string) => void;
  readOnly?: boolean;
  allowTransfer?: boolean;
}) {
  const { data: user } = useCurrentUser();
  const { data: access } = useWorkspaceAccess();
  const canChangeStatus = !readOnly && canChangeIssueStatus(issue, user?.id, (code) => access?.can(code) === true);
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({
    id: issue.id,
    disabled: !canChangeStatus,
    data: { issue },
  });
  const cardAttributes = { ...attributes, "aria-disabled": !canChangeStatus };
  return (
    <article
      ref={setNodeRef}
      className={`kanban-card ${isDragging ? "is-drag-source" : ""} ${canChangeStatus ? "" : "is-locked"}`}
      onPointerDown={(event) => {
        if (
          event.pointerType === "mouse" &&
          event.target instanceof Element &&
          !event.target.closest("button,a,input,select,textarea")
        ) {
          listeners?.onPointerDown?.(event);
        }
      }}
      title={
        readOnly || canChangeStatus
          ? undefined
          : "فقط مسئول این کار یا کاربری با دسترسی ویرایش کارها می‌تواند وضعیت آن را با کشیدن تغییر دهد."
      }
    >
      <div className="kanban-card-top">
        <KanbanReference issue={issue} />
        <div className="issue-actions">
          <button
            type="button"
            className="kanban-drag-handle"
            aria-label={`جابجایی ${issue.name}`}
            disabled={!canChangeStatus}
            {...listeners}
            {...cardAttributes}
          >
            <GripVertical size={18} aria-hidden="true" />
          </button>
          {
            <IssueActionsMenu
              issue={issue}
              project={project}
              readOnly={readOnly}
              allowTransfer={allowTransfer}
              transferMembers={transferMembers}
              transferDisabled={transferDisabled}
              onAssigneeChange={onAssigneeChange}
              transferPresentation={transferPresentation}
            />
          }
        </div>
      </div>

      <h3>
        <UnreadNoteDot unread={issue.hasUnreadNotes} /> {issue.name}
        {issue.recordedAfterWork && <small className="ticket-work-label">ثبت پس‌از انجام</small>}
      </h3>
      <TicketDeadlineBadge badge={issue.deadline ?? undefined} />
      <p className="issue-people">
        فرستنده: {issue.sender?.displayName || "نامشخص"}
        <br />
        مسئول: {issue.assignee?.displayName || "بدون مسئول"}
      </p>
      <div className="label-row">
        {issue.labels?.map((label) => (
          <span key={label}>{label}</span>
        ))}
      </div>
      <footer>
        {!issue.hiddenFields?.includes("priority") && (
          <PriorityBadge priority={issue.priority} code={issue.priorityCode} />
        )}
        <Avatar member={issue.assignee} size="sm" />
      </footer>
    </article>
  );
}

function KanbanColumn({
  id,
  title,
  color,
  issues,
  project,
  transferPresentation,
  onCreate,
  transferMembers,
  transferDisabled,
  onAssigneeChange,
  readOnly = false,
  allowTransfer = false,
}: {
  id: string;
  title: string;
  color: string;
  issues: Issue[];
  project?: Project;
  transferPresentation: "inline" | "menu";
  onCreate?: () => void;
  transferMembers?: Member[];
  transferDisabled?: boolean;
  onAssigneeChange?: (issue: Issue, assigneeId: string) => void;
  readOnly?: boolean;
  allowTransfer?: boolean;
}) {
  const { setNodeRef, isOver } = useDroppable({ id });
  return (
    <section
      ref={setNodeRef}
      className={`kanban-column ${isOver ? "is-over" : ""}`}
      data-status={id}
      aria-label={title}
    >
      <header>
        <span>
          <i style={{ background: color }} />
          {title} <b>{toFa(issues.length)}</b>
        </span>
        {onCreate && (
          <button type="button" onClick={onCreate} aria-label={`افزودن کار به ${title}`}>
            <Plus size={16} />
          </button>
        )}
      </header>
      <div>
        {issues.map((issue) => (
          <KanbanCard
            key={issue.id}
            issue={issue}
            project={project}
            transferPresentation={transferPresentation}
            transferMembers={transferMembers}
            transferDisabled={transferDisabled}
            onAssigneeChange={onAssigneeChange}
            readOnly={readOnly}
            allowTransfer={allowTransfer}
          />
        ))}
        {!issues.length && <p className="column-empty">{readOnly ? "کاری وجود ندارد" : "کار را اینجا رها کنید"}</p>}
      </div>
    </section>
  );
}

export function IssueKanbanBoard({
  issues,
  statusCodes,
  project,
  transferPresentation = "menu",
  onStatusChange,
  states,
  onCreate,
  transferMembers,
  transferDisabled,
  onAssigneeChange,
  readOnly = false,
  allowTransfer = false,
}: {
  issues: Issue[];
  statusCodes?: readonly KanbanStatusCode[];
  project?: Project;
  transferPresentation?: "inline" | "menu";
  onStatusChange: (issue: Issue, status: Status, nativeValue?: string) => void;
  states?: ProjectState[];
  onCreate?: () => void;
  transferMembers?: Member[];
  transferDisabled?: boolean;
  onAssigneeChange?: (issue: Issue, assigneeId: string) => void;
  readOnly?: boolean;
  allowTransfer?: boolean;
}) {
  const { data: user } = useCurrentUser();
  const { data: access } = useWorkspaceAccess();
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }));
  const columns = kanbanColumns(project ? states : undefined, statusCodes);
  const [moving, setMoving] = useState<Issue | null>(null);
  const dragStart = ({ active }: DragStartEvent) => setMoving((active.data.current?.issue as Issue) ?? null);
  const dragEnd = ({ active, over }: DragEndEvent) => {
    setMoving(null);
    const issue = active.data.current?.issue as Issue | undefined;
    const target = columns.find((column) => column.id === over?.id);
    if (
      !readOnly &&
      issue &&
      target &&
      !matchesKanbanColumn(issue, target) &&
      canChangeIssueStatus(issue, user?.id, (code) => access?.can(code) === true)
    )
      onStatusChange(issue, target.status, target.stateId || target.code);
  };

  return (
    <DndContext
      sensors={sensors}
      autoScroll={{ threshold: { x: 0, y: 0.15 } }}
      collisionDetection={kanbanCollision}
      accessibility={{
        screenReaderInstructions: {
          draggable: "برای جابه‌جایی، کارت را بگیرید و روی ستون وضعیت دیگری رها کنید.",
        },
        announcements: {
          onDragStart: ({ active }) => `کار ${issueTitle(active.id, issues)} برداشته شد.`,
          onDragOver: ({ active, over }) =>
            over ? `کار ${issueTitle(active.id, issues)} روی ستون ${columnTitle(over.id, columns)} است.` : undefined,
          onDragEnd: ({ active, over }) =>
            over
              ? `کار ${issueTitle(active.id, issues)} در ستون ${columnTitle(over.id, columns)} رها شد.`
              : `کار ${issueTitle(active.id, issues)} رها شد.`,
          onDragCancel: ({ active }) => `جابه‌جایی کار ${issueTitle(active.id, issues)} لغو شد.`,
        },
      }}
      onDragStart={dragStart}
      onDragEnd={dragEnd}
      onDragCancel={() => setMoving(null)}
    >
      <div className="kanban-board kanban-board-grouped" role="region" aria-label="برد کانبان کارها" tabIndex={0}>
        {kanbanGroups(columns).map((group) => (
          <div
            key={group.category}
            className={`kanban-category kanban-category-${group.category}`}
            style={{ "--kanban-column-count": group.columns.length } as CSSProperties}
            role="group"
            aria-label={group.title}
          >
            <h3 className="kanban-category-title">
              {group.title}{" "}
              <b>
                {toFa(
                  issues.filter((issue) => group.columns.some((column) => matchesKanbanColumn(issue, column))).length
                )}
              </b>
            </h3>
            <div className="kanban-category-columns">
              {group.columns.map((column) => (
                <KanbanColumn
                  key={column.id}
                  {...column}
                  issues={issues.filter((issue) => matchesKanbanColumn(issue, column))}
                  project={project}
                  transferPresentation={transferPresentation}
                  onCreate={readOnly ? undefined : onCreate}
                  transferMembers={transferMembers}
                  transferDisabled={transferDisabled}
                  onAssigneeChange={onAssigneeChange}
                  readOnly={readOnly}
                  allowTransfer={allowTransfer}
                />
              ))}
            </div>
          </div>
        ))}
      </div>
      <DragOverlay dropAnimation={null}>
        {moving ? (
          <article className="kanban-card dragging kanban-card-overlay" dir="rtl">
            <div className="kanban-card-top">
              <KanbanReference issue={moving} />
              <GripVertical size={16} />
            </div>
            <h3>{moving.name}</h3>
            <p className="issue-people">مسئول: {moving.assignee?.displayName || "بدون مسئول"}</p>
          </article>
        ) : null}
      </DragOverlay>
    </DndContext>
  );
}
