import { selectedDeskTab } from "../desk-shortcut-paths";
import type { ContextType } from "react";
import { useEffect, useMemo, useRef, useState } from "react";
import { readWorkFilters, saveWorkFilters, savedFilterUrl, workFilterKey } from "../work-filter-preferences";
import { ClipboardList, LayoutDashboard, List, Plus, RotateCcw } from "lucide-react";
import { Navigate, useSearchParams } from "react-router";
import { WORK_LIST_TABS } from "../work-list-tabs";
import { selectedWorkGroup } from "../work-group-tabs";
import { WorkTypeFilters } from "../work-type-filters";
import {
  selectedTicketTypes,
  ticketTypeFilterParams,
  ticketTypeOptions,
  ticketTypeQueryValue,
  validTicketTypeSelection,
} from "../ticket-types";
import { useEngineCatalog } from "../engine/api";
import { TableTabPicker, useHiddenTabs } from "../engine/table-tab-picker";
import { TableColumnFilterContext } from "../engine/table-column-filter";
import type { ColumnSelections } from "../engine/table-column-filter";
import { canBrowseAllWork } from "../access/permission-map";
import { zonedDateTime } from "@plane/ui";
import {
  api,
  useCurrentUser,
  useMembers,
  useProjects,
  useUpdateIssueStatus,
  useWorkspaceAccess,
  useReassignIssue,
} from "../api";
import { Button, SearchBox, Skeleton, TabBar } from "../components";
import { WorkTable } from "../engine/work-table";
import { useSurface } from "../engine/surface";
import { DataFilterButton, IssueFilterDialog } from "../filter-controls";
import { deadlineFilterError, emptyIssueFilters, issueFilterCount } from "../filter-rules";
import { IssueKanbanBoard } from "../kanban";
import { useUIStore } from "../store";
import { toFa } from "../utils";
import { taskTableParams, useTasksTable } from "../table-hooks";
import { useDebouncedValue, useTablePaging } from "../table-query";
import { TablePagination } from "../table-pagination";
import { StableTableFooter } from "../stable-table-footer";
import { tableAccessScope } from "../table-cache";
import { ErrorState } from "../error-state";
import type { Issue } from "../types";

const EMPTY_WORK: Issue[] = [];

export default function IssuesPage() {
  return <WorkListPage />;
}

export function WorkListPage({ personal = false }: { personal?: boolean }) {
  const { data: user, error } = useCurrentUser();
  const slug = useUIStore((state) => state.workspaceSlug);
  if (error) return <ErrorState message="دریافت حساب کاربری انجام نشد." onRetry={() => window.location.reload()} />;
  if (!slug || !user?.id) return <Skeleton rows={7} />;
  const storageKey = workFilterKey(slug, user.id, personal);
  return <WorkListContent key={storageKey} personal={personal} storageKey={storageKey} />;
}

function WorkListContent({ personal, storageKey }: { personal: boolean; storageKey: string }) {
  const [saved] = useState(() => readWorkFilters(storageKey));
  const [routerParams, setRouterParams] = useSearchParams();
  const [searchParams, setLocalParams] = useState(() => {
    if (savedFilterUrl(routerParams) || !saved.url) return routerParams;
    const merged = new URLSearchParams(routerParams);
    new URLSearchParams(saved.url).forEach((value, key) => merged.set(key, value));
    return merged;
  });
  const lastRouterParams = useRef(routerParams.toString());
  const firstUrlSync = useRef(true);
  useEffect(() => {
    const actual = routerParams.toString();
    if (firstUrlSync.current) {
      firstUrlSync.current = false;
      if (searchParams.toString() !== actual)
        setRouterParams(searchParams, { replace: true, preventScrollReset: true });
    } else if (actual !== lastRouterParams.current) setLocalParams(routerParams);
    lastRouterParams.current = actual;
  }, [routerParams, searchParams, setRouterParams]);
  const setSearchParams = (next: URLSearchParams) => {
    setLocalParams(next);
    setRouterParams(next, { preventScrollReset: true });
  };
  const storedTypes = useMemo(() => selectedTicketTypes(searchParams), [searchParams]);
  const legacyGroup = searchParams.get("work_group");
  const workGroup =
    !searchParams.has("ticket_types") && (legacyGroup === "tickets" || legacyGroup === "administrative")
      ? selectedWorkGroup(searchParams)
      : undefined;
  const catalog = useEngineCatalog();
  const ticketTypes = useMemo(() => ticketTypeOptions(catalog.data?.entities ?? []), [catalog.data?.entities]);
  const selectedTypes = useMemo(
    () => (catalog.data ? validTicketTypeSelection(storedTypes, ticketTypes) : storedTypes),
    [catalog.data, storedTypes, ticketTypes]
  );
  const invalidTypes = Boolean(
    catalog.data && storedTypes?.length && JSON.stringify(selectedTypes) !== JSON.stringify(storedTypes)
  );
  const shownTypes =
    workGroup === "administrative"
      ? ["ticket-administrative"]
      : workGroup === "tickets"
        ? ticketTypes.filter((type) => type.code !== "ticket-administrative").map((type) => type.code)
        : selectedTypes;
  const workGroupPanelId = personal ? "personal-work-group-results" : "all-work-group-results";
  const dashboardFilter = searchParams.get("dashboard_filter") || undefined;
  const dashboardView = searchParams.get("view") || undefined;
  const drilldown = { dashboardFilter, dashboardView };
  const defaultTab = "all";
  const [view, setView] = useState<"list" | "board">(saved.view);
  const [query, setQuery] = useState(saved.query);
  const [filters, setFilters] = useState(saved.filters);
  const [draft, setDraft] = useState(filters);
  const [filterOpen, setFilterOpen] = useState(false);
  const [tab, setTabState] = useState(() => {
    const requested = selectedDeskTab(searchParams, saved.tab);
    const aliases: Record<string, string> = {
      done: "closed",
      history: "all",
      mine: "active",
      sent: "referred",
      received: "active",
      waiting_customer: "portal",
    };
    const value = aliases[requested] || requested;
    return WORK_LIST_TABS.some((item) => item.id === value) ? value : defaultTab;
  });
  const setTab = (next: string) => {
    setTabState(next);
    const params = new URLSearchParams(searchParams);
    params.delete("desk_tab");
    params.set("tab", next);
    setSearchParams(params);
  };
  const routeTab = selectedDeskTab(routerParams, "");
  useEffect(() => {
    if (WORK_LIST_TABS.some((item) => item.id === routeTab)) setTabState(routeTab);
  }, [routeTab]);
  const [columnFilters, setColumnFilters] = useState<ColumnSelections>(saved.columnFilters);
  useEffect(() => {
    saveWorkFilters(storageKey, { view, query, filters, columnFilters, tab, url: savedFilterUrl(searchParams) });
  }, [storageKey, view, query, filters, columnFilters, tab, searchParams]);
  const { data: access, isLoading: accessLoading } = useWorkspaceAccess();
  const canViewAll = Boolean(access && canBrowseAllWork(access.can));
  // Load table metadata alongside the first rows, rather than after they arrive.
  useSurface(personal ? "task" : "ticket", (personal ? Boolean(access) : canViewAll) && view === "list");
  const scope = personal ? ("mine" as const) : ("all" as const);
  const { data: projects = [] } = useProjects(undefined, filterOpen || view === "board");
  const { data: members = [], isLoading: membersLoading } = useMembers(
    undefined,
    undefined,
    filterOpen || view === "board"
  );
  const { data: currentUser } = useCurrentUser();
  const slug = useUIStore((state) => state.workspaceSlug) ?? "";
  const tabPreferenceKey = `work-status:${slug}:${currentUser?.id || "pending"}:${scope}`;
  const [hiddenTabs, setHiddenTabs] = useHiddenTabs(tabPreferenceKey);
  const tabs = WORK_LIST_TABS.map((item) =>
    personal && item.id === "unreferred" ? { ...item, label: "تیکت‌های من" } : item
  );
  const visibleTabs = tabs.filter((item) => !hiddenTabs.includes(item.id));
  const shownTabs = visibleTabs.length ? visibleTabs : tabs.filter((item) => item.id === defaultTab);
  const updateStatus = useUpdateIssueStatus(slug);
  const reassign = useReassignIssue(slug);
  const canCreate = access?.can("Issue.Create") === true;
  const setCreate = useUIStore((state) => state.setCreateOpen);
  const today = zonedDateTime(new Date(), currentUser?.timeZone)!.date;
  const search = useDebouncedValue(query);
  const activeTab = shownTabs.some((item) => item.id === tab)
    ? tab
    : (shownTabs.find((item) => item.id === defaultTab) || shownTabs[0]).id;
  const paging = useTablePaging("issues", [
    selectedTypes,
    workGroup,
    search,
    activeTab,
    filters,
    columnFilters,
    dashboardFilter,
    dashboardView,
  ]);
  const table = useTasksTable({
    ticketTypes: selectedTypes ?? undefined,
    workGroup,
    ...drilldown,
    view: scope,
    unifiedTabs: true,
    columnFilters,
    tab: activeTab,
    q: search,
    filters,
    today,
    ...paging,
    enabled: personal ? Boolean(access) : canViewAll,
    includeCounts: false,
  });
  const counters = useTasksTable({
    ticketTypes: selectedTypes ?? undefined,
    workGroup,
    ...drilldown,
    view: scope,
    unifiedTabs: true,
    columnFilters,
    tab: "all",
    q: search,
    filters,
    today,
    page: 1,
    pageSize: 10,
    countsOnly: true,
    // Paging must not re-enable (and refetch) the unchanged global counters.
    enabled: Boolean(table.data),
  });
  // The filter dialog previews how many tasks its draft would match.
  const preview = useTasksTable({
    ticketTypes: selectedTypes ?? undefined,
    workGroup,
    ...drilldown,
    view: scope,
    unifiedTabs: true,
    columnFilters,
    tab: activeTab,
    q: search,
    filters: draft,
    today,
    page: 1,
    pageSize: 10,
    countsOnly: true,
    enabled: (personal ? Boolean(access) : canViewAll) && filterOpen && !deadlineFilterError(draft),
  });
  const filtered = table.data?.rows ?? EMPTY_WORK;
  const displayScope = JSON.stringify([storageKey, tableAccessScope(currentUser?.id, access), scope]);
  const lastPage = useRef<{ scope: string; rows: Issue[] } | null>(null);
  useEffect(() => {
    if (table.data) lastPage.current = { scope: displayScope, rows: table.data.rows };
    else if (lastPage.current?.scope !== displayScope) lastPage.current = null;
  }, [displayScope, table.data]);
  // Keep the previous geometry while a new filter loads, but mask its contents
  // and interactions. Never retain rows across account/permission boundaries.
  const retained = lastPage.current?.scope === displayScope ? lastPage.current.rows : EMPTY_WORK;
  const displayRows = table.data?.rows ?? (table.isFetching && !table.error ? retained : EMPTY_WORK);
  const pendingRows = !table.data && table.isFetching;
  const exportParams = useMemo(
    () =>
      taskTableParams({
        ticketTypes: selectedTypes ?? undefined,
        workGroup,
        dashboardFilter,
        dashboardView,
        view: scope,
        tab: activeTab,
        unifiedTabs: true,
        columnFilters,
        q: search,
        filters,
        today,
      }),
    [selectedTypes, workGroup, dashboardFilter, dashboardView, scope, activeTab, columnFilters, search, filters, today]
  );
  const counts = counters.data?.tab_counts ?? {};
  const loading = table.isLoading;
  const pager = (
    <TablePagination
      page={table.data?.page ?? 1}
      pages={table.data?.pages ?? 1}
      count={table.data?.count ?? 0}
      pageSize={paging.pageSize}
      onPage={paging.setPage}
      onPageSize={paging.setPageSize}
      loading={table.isFetching}
      label="کار"
    />
  );
  const columnFilterContext = useMemo<NonNullable<ContextType<typeof TableColumnFilterContext>>>(
    () => ({
      cacheKey: JSON.stringify([
        slug,
        currentUser?.id,
        tableAccessScope(currentUser?.id, access),
        scope,
        workGroup,
        selectedTypes,
        activeTab,
        search,
        filters,
        columnFilters,
        dashboardFilter,
        dashboardView,
      ]),
      selected: columnFilters,
      onChange: (field, values) => setColumnFilters((previous) => ({ ...previous, [field]: values })),
      load: async (field, optionSearch, page, signal) =>
        (
          await api.get(`/api/workspaces/${slug}/tasks/table/`, {
            signal,
            params: {
              view: scope,
              work_group: workGroup,
              ticket_types: ticketTypeQueryValue(selectedTypes),
              tab: activeTab,
              tabs: "unified",
              q: search,
              today,
              column_filters: JSON.stringify(columnFilters),
              dashboard_filter: dashboardFilter,
              dashboard_view: dashboardView,
              include_counts: false,
              options_for: field,
              options_q: optionSearch,
              options_page: page,
              statuses: filters.statuses,
              priorities: filters.priorities,
              project_ids: filters.projectIds,
              assignee_ids: filters.assigneeIds,
              deadline: filters.deadline,
              due_from: filters.dueFrom,
              due_to: filters.dueTo,
            },
          })
        ).data,
    }),
    [
      slug,
      currentUser?.id,
      scope,
      access,
      workGroup,
      selectedTypes,
      activeTab,
      search,
      filters,
      columnFilters,
      today,
      dashboardFilter,
      dashboardView,
    ]
  );
  const activeFilterCount =
    issueFilterCount(filters) +
    Object.values(columnFilters).filter((values) => values.length).length +
    (selectedTypes !== null || workGroup ? 1 : 0) +
    (dashboardFilter || dashboardView ? 1 : 0);
  const searchToolbar = (
    <div className="work-list-search-tools">
      <SearchBox value={query} onChange={setQuery} placeholder="جستجوی عنوان، شناسه یا فرستنده…" />
      {(dashboardFilter || dashboardView) && (
        <Button
          variant="ghost"
          onClick={() => {
            const next = new URLSearchParams(searchParams);
            next.delete("dashboard_filter");
            next.delete("view");
            setSearchParams(next);
          }}
        >
          حذف فیلتر نمودار ×
        </Button>
      )}
      <DataFilterButton
        count={activeFilterCount}
        open={filterOpen}
        onClick={() => {
          setDraft(filters);
          setFilterOpen(true);
        }}
      />
      {(activeFilterCount > 0 || query) && (
        <Button
          variant="ghost"
          icon={RotateCcw}
          onClick={() => {
            setFilters(emptyIssueFilters());
            setColumnFilters({});
            setQuery("");
            const next = ticketTypeFilterParams(searchParams, null);
            next.delete("dashboard_filter");
            next.delete("view");
            setSearchParams(next);
          }}
        >
          پاک کردن فیلترها
        </Button>
      )}
    </div>
  );
  if (accessLoading) return <Skeleton rows={7} />;
  if (!personal && !canViewAll) return <Navigate to="/my-work" replace />;
  return (
    <div className={personal ? "my-work-page" : "issues-page"}>
      {invalidTypes && (
        <p role="status" className="text-sm text-custom-text-200">
          بعضی نوع‌های ذخیره‌شده غیرفعال یا حذف شده‌اند؛ فیلتر با نوع‌های معتبر اجرا می‌شود.
          <Button variant="ghost" onClick={() => setSearchParams(ticketTypeFilterParams(searchParams, selectedTypes))}>
            اصلاح فیلتر ذخیره‌شده
          </Button>
        </p>
      )}
      <section className="panel work-list-panel" aria-label={personal ? "فهرست کارهای من" : "فهرست کارها"}>
        <div className="work-list-top">
          <div className="work-list-title">
            <span className="work-list-title-icon">
              <ClipboardList size={23} aria-hidden="true" />
            </span>
            <div>
              <span className="work-list-eyebrow">میز کار</span>
              <h1>{personal ? "کارهای من" : "همه کارها"}</h1>
            </div>
            <span className="work-list-result-count" role="status">
              {toFa(table.data?.count ?? 0)} کار
            </span>
          </div>
          <div className="work-list-main-actions">
            <div className="view-switcher" aria-label="نمای کارها">
              <button
                type="button"
                aria-pressed={view === "list"}
                className={view === "list" ? "active" : ""}
                onClick={() => setView("list")}
              >
                <List size={16} /> جدول
              </button>
              <button
                type="button"
                aria-pressed={view === "board"}
                className={view === "board" ? "active" : ""}
                onClick={() => setView("board")}
              >
                <LayoutDashboard size={16} /> کانبان
              </button>
            </div>
            {canCreate && (
              <Button icon={Plus} onClick={() => setCreate(true, "issue")}>
                کار جدید
              </Button>
            )}
          </div>
        </div>
        <div className="work-list-filter-area">
          {searchToolbar}
          <WorkTypeFilters
            options={ticketTypes}
            selected={shownTypes}
            loading={catalog.isLoading}
            error={Boolean(catalog.error)}
            onRetry={() => void catalog.refetch()}
            onChange={(next) => setSearchParams(ticketTypeFilterParams(searchParams, next))}
          />
        </div>
        <div className="work-group-panel" id={workGroupPanelId} role="region" aria-label="نتایج کارها">
          <div className="work-list-controls" role="group" aria-label="وضعیت پیگیری">
            <div className="work-status-heading">
              <span>وضعیت پیگیری</span>
              <TableTabPicker
                label="نمایش تب‌ها"
                includeMain={false}
                tabs={tabs.map((item) => ({ id: item.id, title: item.label }))}
                hidden={hiddenTabs.filter((id) => !shownTabs.some((item) => item.id === id))}
                onChange={(next) => {
                  setHiddenTabs(next);
                  const nextTabs = tabs.filter((item) => !next.includes(item.id));
                  setTab(
                    nextTabs.some((item) => item.id === activeTab)
                      ? activeTab
                      : (nextTabs.find((item) => item.id === defaultTab) || nextTabs[0] || WORK_LIST_TABS[0]).id
                  );
                }}
              />
            </div>
            <TabBar
              active={activeTab}
              onChange={setTab}
              items={shownTabs.map((item) => ({ id: item.id, label: item.label, count: counts[item.id] }))}
            />
          </div>
          {filterOpen && (
            <IssueFilterDialog
              filters={filters}
              issues={filtered}
              projects={projects}
              members={members}
              query={query}
              today={today}
              timeZone={currentUser?.timeZone}
              loading={preview.isFetching || membersLoading}
              serverCount={preview.data?.tab_counts?.[activeTab] ?? 0}
              onDraftChange={setDraft}
              onClose={() => setFilterOpen(false)}
              onApply={(next) => {
                setFilters(next);
                setFilterOpen(false);
              }}
            />
          )}
          {personal && activeTab === "unreferred" && table.data?.count === 0 && !table.isFetching && !table.error && (
            <p role="status">هیچ تیکتی با مسئولیت شما در این فهرست وجود ندارد.</p>
          )}
          {table.error && <ErrorState message="دریافت کارها انجام نشد." onRetry={() => void table.refetch()} />}
          {view === "list" ? (
            <div className="table-card issue-list-card" aria-busy={table.isFetching}>
              <p role="status" className="work-table-fetch-status text-sm text-custom-text-200">
                {table.isFetching ? "در حال دریافت کارها…" : "\u00a0"}
              </p>
              <div
                aria-hidden={pendingRows || undefined}
                inert={pendingRows}
                style={{ visibility: pendingRows ? "hidden" : undefined }}
              >
                <TableColumnFilterContext.Provider value={columnFilterContext}>
                  <WorkTable
                    issues={displayRows}
                    code={personal ? "task" : "ticket"}
                    personal={personal}
                    exportParams={exportParams}
                  />
                </TableColumnFilterContext.Provider>
                <StableTableFooter>{pager}</StableTableFooter>
              </div>
            </div>
          ) : loading ? (
            <Skeleton rows={7} />
          ) : (
            <>
              <p className="kanban-scroll-hint">
                برای تغییر وضعیت، کارت را روی ستون مقصد رها کنید. در صفحه‌های کوچک ستون‌ها زیر هم قرار می‌گیرند.
              </p>
              <IssueKanbanBoard
                issues={filtered}
                statusCodes={["todo", "queued", "in_progress", "done"]}
                onStatusChange={(issue, nextStatus, nativeValue) =>
                  updateStatus.mutate({ issue, status: nextStatus, nativeValue })
                }
                readOnly={false}
                onCreate={canCreate ? () => setCreate(true, "issue") : undefined}
                transferMembers={members}
                transferDisabled={reassign.isPending}
                onAssigneeChange={(issue, assigneeId) => reassign.mutate({ issue, assigneeId })}
              />
            </>
          )}
          {view === "board" && !loading && filtered.length > 0 && <div className="table-card">{pager}</div>}
        </div>
      </section>
    </div>
  );
}
