import { selectedDeskTab } from "../desk-shortcut-paths";
import { ErrorNotice, ErrorState } from "../error-state";
import { EngineRecordForm } from "../engine/record-form";
import { SurfaceForm } from "../engine/surface";
import { WorkTable } from "../engine/work-table";
import type { FormValues } from "@plane/ui";
import { IdentifierBadge, SearchableSelect, jalaliToDateOnly, parseDateOnly, zonedDateTime } from "@plane/ui";
import { jalaaliMonthLength } from "jalaali-js";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity,
  Archive,
  CalendarDays,
  CheckCircle2,
  CircleDot,
  Clock3,
  MoreHorizontal,
  Plus,
  Settings2,
  Sparkles,
  Target,
  Trash2,
  Users,
} from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  useActivities,
  useAddProjectMember,
  useArchiveProject,
  useCreateCycle,
  useCurrentUser,
  useDeleteProject,
  useMembers,
  useProject,
  useRemoveProjectMember,
  useReassignIssue,
  useStates,
  useUpdateIssueStatus,
  useWorkspaceAccess,
  useWorkCalendar,
  useCycles,
  errorMessage,
} from "../api";
import { Avatar, AvatarStack, Button, EmptyState, IssueRow, PersianDateInput, Skeleton, TabBar } from "../components";
import { IssueCalendar } from "../issue-calendar";
import { LayerChips } from "../work-calendar/components";
import { dayChips } from "../work-calendar/model";
import type { LayerId } from "../work-calendar/model";
import { useUIStore } from "../store";
import { IssueKanbanBoard } from "../kanban";
import { useDismissMenu } from "../use-dismiss-menu";
import { persianDate, plainText, toFa } from "../utils";
import { ProjectResponsibles } from "./project-responsibles";
import { useNavigationDocument } from "../navigation";
import { categoryUrl } from "../navigation-paths";
import { useTasksTable } from "../table-hooks";
import { useTablePaging } from "../table-query";
import { TablePagination } from "../table-pagination";
import { emptyIssueFilters } from "../filter-rules";
import type { Issue } from "../types";

const tabs = [
  { id: "overview", label: "نمای کلی" },
  { id: "issues", label: "کارها" },
  { id: "board", label: "برد" },
  { id: "cycles", label: "چرخه‌ها" },
  { id: "calendar", label: "تقویم" },
  { id: "activity", label: "فعالیت" },
  { id: "members", label: "اعضا" },
  { id: "settings", label: "تنظیمات" },
];
const projectCalendarLayers = new Set<LayerId>(["meeting", "mission", "event", "absence", "presence", "busy"]);

export default function ProjectDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [tab, setTab] = useState(selectedDeskTab(params, "overview"));
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useDismissMenu(menuOpen, () => setMenuOpen(false));
  const slug = useUIStore((state) => state.workspaceSlug) ?? "";
  const setCreate = useUIStore((state) => state.setCreateOpen);
  const projectQuery = useProject(id);
  const paging = useTablePaging("project-work", [id, tab]);
  const workFilters = { ...emptyIssueFilters(), projectIds: [id] };
  const issuesQuery = useTasksTable({
    view: "all",
    tab: "all",
    q: "",
    today: "",
    unifiedTabs: true,
    filters: workFilters,
    page: ["overview", "activity"].includes(tab) ? 1 : paging.page,
    pageSize: ["overview", "activity"].includes(tab) ? 10 : paging.pageSize,
    includeCounts: false,
    enabled: Boolean(id) && ["overview", "issues", "board", "activity"].includes(tab),
  });
  const countsQuery = useTasksTable({
    view: "all",
    tab: "all",
    q: "",
    today: "",
    unifiedTabs: true,
    filters: workFilters,
    page: 1,
    pageSize: 10,
    countsOnly: true,
    enabled: Boolean(id) && tab === "overview",
  });
  const statesQuery = useStates(id, undefined, ["issues", "board"].includes(tab));
  const membersQuery = useMembers(undefined, id, ["overview", "members", "settings", "board"].includes(tab));
  const workspaceMembersQuery = useMembers(undefined, undefined, tab === "settings");
  const { data: access } = useWorkspaceAccess();
  const navigation = useNavigationDocument();
  const { data: currentUser } = useCurrentUser();
  const canManage = access?.can("Project.Edit") === true;
  const cyclesQuery = useCycles(id, undefined, tab === "cycles");
  const projectErrorStatus = (projectQuery.error as { response?: { status?: number } } | null)?.response?.status;
  const accessRevoked = projectQuery.isError && (projectErrorStatus === 403 || projectErrorStatus === 404);
  const project = accessRevoked ? undefined : projectQuery.data;
  const issues = issuesQuery.data?.rows ?? [];
  const members = membersQuery.data ?? [];
  const activityQuery = useActivities(id, issues, undefined, tab === "activity");
  const updateStatus = useUpdateIssueStatus(slug);
  const reassign = useReassignIssue(slug);
  const archive = useArchiveProject(slug, id);
  const deleteProject = useDeleteProject(slug, id);
  const counts = countsQuery.data?.tab_counts;
  const progress = counts?.all ? Math.round(((counts.closed || 0) / counts.all) * 100) : 0;
  const pager = (
    <TablePagination
      page={issuesQuery.data?.page ?? paging.page}
      pages={issuesQuery.data?.pages ?? 1}
      count={issuesQuery.data?.count ?? 0}
      pageSize={paging.pageSize}
      onPage={paging.setPage}
      onPageSize={paging.setPageSize}
      loading={issuesQuery.isFetching}
      label="کار"
    />
  );

  useEffect(() => {
    if (access && !canManage && tab === "settings") setTab("overview");
  }, [access, canManage, tab]);
  useEffect(() => {
    setTab(selectedDeskTab(params, "overview"));
  }, [params]);

  if (projectQuery.isLoading) return <Skeleton rows={5} />;
  if (accessRevoked) return <EmptyState title="پروژه پیدا نشد" description="پروژه حذف شده یا به آن دسترسی ندارید." />;
  if (projectQuery.isError && !project) {
    return (
      <ErrorState
        message={errorMessage(projectQuery.error, "دریافت جزئیات پروژه انجام نشد.")}
        onRetry={() => void projectQuery.refetch()}
      />
    );
  }
  if (!project) return <Skeleton rows={5} />;
  return (
    <div>
      {projectQuery.isError && (
        <ErrorState
          message={errorMessage(projectQuery.error, "دریافت جزئیات تازهٔ پروژه انجام نشد.")}
          onRetry={() => void projectQuery.refetch()}
        />
      )}
      <div className="project-hero">
        <div className="project-title">
          <div>
            <h1>{project.name}</h1>
            <IdentifierBadge value={project.identifier} label="شناسه پروژه" />
          </div>
        </div>
        <div className="page-actions">
          {navigation?.categories.some((category) => category.id === "assistant") && (
            <Link
              className="button button-secondary"
              to={categoryUrl(navigation, `/assistant?project=${encodeURIComponent(id)}`)}
            >
              <Sparkles aria-hidden="true" size={16} /> تحلیل پروژه
            </Link>
          )}
          <Link className="button button-secondary" to={`/edit/project/${id}`}>
            فرم کامل پروژه
          </Link>
          <Button variant="secondary" icon={Users} onClick={() => setTab("members")}>
            اعضای پروژه{membersQuery.data ? ` (${toFa(members.length)})` : ""}
          </Button>
          {access?.can("Issue.Create") && (
            <Button icon={Plus} onClick={() => setCreate(true, "issue")}>
              کار جدید
            </Button>
          )}
          {canManage && (
            <div className="menu-anchor" ref={menuRef}>
              <button className="icon-button" aria-label="منوی پروژه" onClick={() => setMenuOpen((value) => !value)}>
                <MoreHorizontal size={19} />
              </button>
              {menuOpen && (
                <div className="action-menu">
                  <button
                    onClick={() => {
                      setTab("settings");
                      setMenuOpen(false);
                    }}
                  >
                    ویرایش مشخصات
                  </button>
                  <button
                    onClick={() => {
                      archive.mutate();
                      setMenuOpen(false);
                    }}
                  >
                    <Archive size={15} /> بایگانی پروژه
                  </button>
                  <button
                    className="danger-action"
                    disabled={!access?.can("Project.Delete") || deleteProject.isPending}
                    onClick={() => {
                      setMenuOpen(false);
                      if (window.confirm(`پروژه «${project.name}» و همه اطلاعات وابسته به آن حذف شود؟`)) {
                        deleteProject.mutate(undefined, { onSuccess: () => navigate("/projects", { replace: true }) });
                      }
                    }}
                  >
                    <Trash2 size={15} /> حذف پروژه
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
      <TabBar
        items={tabs
          .filter((item) => item.id !== "settings" || canManage)
          .map((item) => ({
            id: item.id,
            label: item.label,
            count: item.id === "issues" ? issuesQuery.data?.count : undefined,
          }))}
        active={tab}
        onChange={setTab}
      />
      {(tab === "overview" || tab === "members") && <ProjectResponsibles key={id} projectId={id} />}
      {["overview", "issues", "board", "activity"].includes(tab) && issuesQuery.isError && (
        <ErrorState
          message={errorMessage(issuesQuery.error, "دریافت کارهای پروژه انجام نشد.")}
          onRetry={() => void issuesQuery.refetch()}
        />
      )}
      {tab === "overview" && countsQuery.isError && (
        <ErrorState
          message={errorMessage(countsQuery.error, "دریافت آمار پروژه انجام نشد.")}
          onRetry={() => void countsQuery.refetch()}
        />
      )}
      {tab === "overview" && (
        <Overview
          project={project}
          issues={issues}
          members={members}
          progress={progress}
          counts={counts}
          loading={issuesQuery.isLoading || countsQuery.isLoading}
          onIssues={() => setTab("issues")}
        />
      )}
      {tab === "issues" && !issuesQuery.isError && (
        <div className="panel tab-content">
          {issuesQuery.isLoading ? (
            <Skeleton rows={6} />
          ) : issues.length ? (
            <>
              <WorkTable issues={issues} project={project} />
              {pager}
            </>
          ) : (
            <EmptyState
              title="هنوز کاری ثبت نشده"
              description="اولین کار این پروژه را ایجاد کنید."
              action={
                access?.can("Issue.Create") ? (
                  <Button icon={Plus} onClick={() => setCreate(true, "issue")}>
                    کار جدید
                  </Button>
                ) : undefined
              }
            />
          )}
        </div>
      )}
      {tab === "board" && (
        <section className="panel work-list-panel" aria-label="برد کانبان پروژه">
          <IssueKanbanBoard
            issues={issues}
            project={project}
            states={statesQuery.data}
            onStatusChange={(issue, status, nativeValue) => updateStatus.mutate({ issue, status, nativeValue })}
            transferPresentation="inline"
            onCreate={access?.can("Issue.Create") ? () => setCreate(true, "issue") : undefined}
            transferMembers={members}
            transferDisabled={reassign.isPending}
            onAssigneeChange={(issue, assigneeId) => reassign.mutate({ issue, assigneeId })}
          />
          {pager}
        </section>
      )}
      {tab === "cycles" && (
        <CyclesTab
          slug={slug}
          projectId={id}
          cycles={cyclesQuery.data ?? []}
          loading={cyclesQuery.isLoading}
          canManage={canManage}
        />
      )}
      {tab === "calendar" && (
        <div className="panel tab-content">
          <h2>رویدادهای تقویم</h2>
          <ProjectCalendar timeZone={currentUser?.timeZone} />
        </div>
      )}
      {tab === "members" && (
        <section className="panel tab-content project-member-list">
          <h2>اعضای پروژه</h2>
          {members.length ? (
            members.map((member) => (
              <div key={member.id}>
                <span>
                  <Avatar member={member} size="sm" /> {member.displayName}
                </span>
              </div>
            ))
          ) : (
            <EmptyState title="عضوی ثبت نشده است" description="اعضای پروژه در تنظیمات آن افزوده می‌شوند." />
          )}
          {canManage && (
            <Button variant="secondary" onClick={() => setTab("settings")}>
              مدیریت اعضا
            </Button>
          )}
        </section>
      )}
      {tab === "activity" && (
        <div className="panel tab-content">
          <h2>تاریخچه فعالیت واقعی</h2>
          {activityQuery.isLoading ? (
            <Skeleton rows={5} />
          ) : activityQuery.data?.length ? (
            activityQuery.data.map((item) => (
              <article className="activity-row" key={item.id}>
                <span>
                  <Activity size={17} />
                </span>
                <div>
                  <strong>{item.actor}</strong>
                  <p>{item.message}</p>
                  <time>{persianDate(item.createdAt)}</time>
                </div>
              </article>
            ))
          ) : (
            <EmptyState
              icon={Activity}
              title="فعالیتی ثبت نشده"
              description="تغییرات کارها در این بخش نمایش داده می‌شود."
            />
          )}
        </div>
      )}
      {tab === "settings" && canManage && (
        <ProjectSettings
          slug={slug}
          project={project}
          members={members}
          workspaceMembers={workspaceMembersQuery.data ?? []}
        />
      )}
    </div>
  );
}

function Overview({
  project,
  issues,
  members,
  progress,
  counts,
  loading,
  onIssues,
}: {
  project: NonNullable<ReturnType<typeof useProject>["data"]>;
  issues: Issue[];
  members: NonNullable<ReturnType<typeof useMembers>["data"]>;
  progress: number;
  counts?: Record<string, number>;
  loading: boolean;
  onIssues: () => void;
}) {
  const lead = project.projectLead ?? members.find((member) => member.id === project.projectLeadId);
  return (
    <div className="project-overview redesigned-overview">
      <section className="overview-main">
        <div className="stats-grid project-stats">
          <article>
            <span className="stat-icon blue">
              <CircleDot size={21} />
            </span>
            <div>
              <p>کل کارها</p>
              <strong>{toFa(counts?.all ?? 0)}</strong>
            </div>
          </article>
          <article>
            <span className="stat-icon green">
              <CheckCircle2 size={21} />
            </span>
            <div>
              <p>تکمیل‌شده</p>
              <strong>{toFa(counts?.closed ?? 0)}</strong>
            </div>
          </article>
          <article>
            <span className="stat-icon orange">
              <Clock3 size={21} />
            </span>
            <div>
              <p>در جریان</p>
              <strong>{toFa(counts?.in_progress ?? 0)}</strong>
            </div>
          </article>
        </div>
        <div className="panel">
          <div className="section-header">
            <div>
              <h2>کارهای اخیر</h2>
              <p>داده مستقیم از پروژه</p>
            </div>
            <button onClick={onIssues}>مشاهده همه</button>
          </div>
          {loading ? (
            <Skeleton />
          ) : (
            issues.slice(0, 5).map((issue) => <IssueRow key={issue.id} issue={issue} project={project} />)
          )}
        </div>
      </section>
      <aside>
        <div className="panel project-about-new">
          <header>
            <span>
              <Target size={18} />
            </span>
            <div>
              <h2>درباره پروژه</h2>
              <p>نمای زنده وضعیت و تیم</p>
            </div>
          </header>
          <div className="about-progress">
            <div>
              <strong>{toFa(progress)}٪</strong>
              <span>پیشرفت کل</span>
            </div>
            <span className="progress">
              <i style={{ width: `${progress}%`, background: project.color }} />
            </span>
            <small>
              {toFa(counts?.closed ?? 0)} از {toFa(counts?.all ?? 0)} کار تکمیل شده
            </small>
          </div>
          <div className="about-meta">
            <div>
              <span>
                <CalendarDays size={16} /> تاریخ پایان
              </span>
              <strong>{persianDate(project.targetDate)}</strong>
            </div>
            <div>
              <span>
                <Settings2 size={16} /> مدیر پروژه
              </span>
              <strong>{lead?.displayName || "تعیین نشده"}</strong>
            </div>
          </div>
          <div className="about-team">
            <div>
              <span>اعضای پروژه</span>
              <b>{toFa(members.length)} نفر</b>
            </div>
            <AvatarStack members={members} max={6} />
            <div className="member-names">
              {members.slice(0, 4).map((member) => (
                <span key={member.id}>
                  <Avatar member={member} size="sm" />
                  {member.displayName}
                </span>
              ))}
            </div>
          </div>
        </div>
      </aside>
    </div>
  );
}

function ProjectCalendar({ timeZone }: { timeZone?: string }) {
  const [date, setDate] = useState(() => zonedDateTime(new Date(), timeZone)!.date);
  const month = parseDateOnly(date)!;
  const calendar = useWorkCalendar(
    undefined,
    jalaliToDateOnly(month.jy, month.jm, 1),
    jalaliToDateOnly(month.jy, month.jm, jalaaliMonthLength(month.jy, month.jm))
  );
  return (
    <IssueCalendar
      issues={[]}
      projects={[]}
      timeZone={timeZone}
      isLoading={calendar.isLoading}
      emptyHidden
      hideIssueCount
      value={date}
      onValueChange={setDate}
      renderDay={(day) => <LayerChips chips={dayChips(calendar.data, day, projectCalendarLayers)} />}
    />
  );
}

function CyclesTab({
  slug,
  projectId,
  cycles,
  loading,
  canManage,
}: {
  slug: string;
  projectId: string;
  cycles: NonNullable<ReturnType<typeof useCycles>["data"]>;
  loading: boolean;
  canManage: boolean;
}) {
  const [name, setName] = useState(""),
    [start, setStart] = useState(""),
    [end, setEnd] = useState("");
  const createCycle = useCreateCycle(slug, projectId);
  const submit = (event: FormEvent, custom_values: FormValues) => {
    event.preventDefault();
    if (name.trim() && !createCycle.isPending && !(start && end && end <= start))
      createCycle.mutate(
        { name, start_date: start || undefined, end_date: end || undefined, custom_values },
        {
          onSuccess: () => {
            setName("");
            setStart("");
            setEnd("");
          },
        }
      );
  };
  return (
    <div className={canManage ? "split-tab" : ""}>
      {canManage && (
        <SurfaceForm key={cycles.length} code="cycles" className="panel cycle-form" onSubmit={submit}>
          <h2>چرخه جدید</h2>
          <label>
            <span>نام چرخه</span>
            <input disabled={createCycle.isPending} value={name} onChange={(e) => setName(e.target.value)} required />
          </label>
          <label htmlFor="cycle-start">
            <span>شروع</span>
            <PersianDateInput
              label="شروع"
              disabled={createCycle.isPending}
              id="cycle-start"
              value={start}
              onChange={setStart}
            />
          </label>
          <label htmlFor="cycle-end">
            <span>پایان</span>
            <PersianDateInput
              label="پایان"
              disabled={createCycle.isPending}
              id="cycle-end"
              value={end}
              onChange={setEnd}
            />
          </label>
          <ErrorNotice message={start && end && end <= start && "پایان چرخه باید بعد از شروع آن باشد."} />
          <ErrorNotice message={createCycle.isError && errorMessage(createCycle.error, "ساخت چرخهٔ پروژه انجام نشد")} />
          <Button type="submit" icon={Plus} disabled={createCycle.isPending || Boolean(start && end && end <= start)}>
            ساخت چرخه
          </Button>
        </SurfaceForm>
      )}
      <section className="panel tab-content">
        <h2>چرخه‌های پروژه</h2>
        {loading ? (
          <Skeleton />
        ) : cycles.length ? (
          cycles.map((cycle) => (
            <article className="cycle-card" key={cycle.id}>
              <div>
                <strong>{cycle.name}</strong>
                <p>{plainText(cycle.description || "بدون توضیح")}</p>
              </div>
              <span>
                {persianDate(cycle.startDate)} تا {persianDate(cycle.endDate)}
              </span>
            </article>
          ))
        ) : (
          <EmptyState title="چرخه‌ای وجود ندارد" description="اولین چرخه زمانی پروژه را بسازید." />
        )}
      </section>
    </div>
  );
}

function ProjectSettings({
  slug,
  project,
  members,
  workspaceMembers,
}: {
  slug: string;
  project: NonNullable<ReturnType<typeof useProject>["data"]>;
  members: NonNullable<ReturnType<typeof useMembers>["data"]>;
  workspaceMembers: NonNullable<ReturnType<typeof useMembers>["data"]>;
}) {
  const { data: access } = useWorkspaceAccess();
  const addMember = useAddProjectMember(slug, project.id);
  const removeMember = useRemoveProjectMember(slug, project.id);
  const [memberToAdd, setMemberToAdd] = useState("");
  return (
    <section className="panel project-settings-form">
      <IdentifierBadge value={project.identifier} label="شناسه پروژه" />
      <EngineRecordForm code="project" id={project.id} optionsRevision={members.map((member) => member.id).join(",")} />
      {access?.can("Project.Member.Manage") && (
        <section className="project-member-settings">
          <h3>اعضای پروژه</h3>
          <div className="add-project-member">
            <SearchableSelect
              label="انتخاب عضو فضای کاری"
              disabled={addMember.isPending}
              value={memberToAdd}
              onChange={setMemberToAdd}
              options={workspaceMembers
                .filter((candidate) => !members.some((member) => member.id === candidate.id))
                .map((member) => ({
                  id: member.id,
                  title: member.displayName,
                  description: member.email,
                  disabled: member.isActive === false,
                }))}
            />
            <Button
              icon={Plus}
              disabled={!memberToAdd || addMember.isPending}
              onClick={() => addMember.mutate(memberToAdd, { onSuccess: () => setMemberToAdd("") })}
            >
              افزودن به پروژه
            </Button>
          </div>
          <div className="project-member-list">
            {members.map((member) => (
              <div key={member.id}>
                <span>
                  <Avatar member={member} size="sm" />
                  {member.displayName}
                </span>
                <button
                  type="button"
                  disabled={!member.membershipId || removeMember.isPending}
                  onClick={() =>
                    member.membershipId &&
                    window.confirm(`حذف ${member.displayName} از پروژه؟`) &&
                    removeMember.mutate(member.membershipId)
                  }
                >
                  حذف
                </button>
              </div>
            ))}
          </div>
        </section>
      )}
    </section>
  );
}
