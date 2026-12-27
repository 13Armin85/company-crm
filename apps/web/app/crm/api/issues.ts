import { projectStateForStatus } from "../issue-status";
/** Hooks for work items: project issues and workspace tasks share one Issue model. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { updateCachedWork, rollbackCachedWork, reconcileCachedWork } from "../table-cache";
import type { Issue, Member, Status } from "../types";
import { api, toastError, toastSuccess, unwrap, useSlug } from "./client";
import { mapIssue, mapState, mapWorkspaceTask } from "./mappers";
import { statusFa } from "../utils";
import { WORK_STATUS_LABELS } from "../work-statuses";
import { useProjects } from "./projects";
import { workspaceMembers } from "./workspace";

export const useIssues = (providedSlug?: string, projectId?: string, enabled = true) => {
  const slug = useSlug(providedSlug),
    client = useQueryClient(),
    projectsQuery = useProjects(slug, enabled);
  return useQuery({
    queryKey: ["issues", slug, projectId ?? "all", projectsQuery.data?.map((p) => p.id).join(",")],
    enabled: enabled && Boolean(slug && (projectId || projectsQuery.data)),
    queryFn: async ({ signal }): Promise<Issue[]> => {
      const [members, workspaceTaskResponse] = await Promise.all([
        // Shares the cached member list instead of downloading it once per issue query.
        client.fetchQuery({
          queryKey: ["members", slug, "workspace"],
          queryFn: ({ signal: sharedSignal }) => workspaceMembers(slug, sharedSignal),
        }),
        projectId ? Promise.resolve({ data: [] }) : api.get(`/api/workspaces/${slug}/tasks/`, { signal }),
      ]);
      const projectIssues = (
        await Promise.all(
          (projectId ? [projectId] : (projectsQuery.data ?? []).map((p) => p.id)).map(async (id) => {
            const [issueResponse, states] = await Promise.all([
              api.get(`/api/workspaces/${slug}/projects/${id}/issues/?expand=state,assignees,labels,project`, {
                signal,
              }),
              client.fetchQuery({
                queryKey: ["states", slug, id],
                queryFn: async ({ signal: stateSignal }) =>
                  unwrap<Record<string, unknown>[]>(
                    (await api.get(`/api/workspaces/${slug}/projects/${id}/states/`, { signal: stateSignal })).data
                  ).map(mapState),
              }),
            ]);
            const project = projectsQuery.data?.find((candidate) => candidate.id === id);
            return unwrap<Record<string, unknown>[]>(issueResponse.data).map((item) =>
              mapIssue(item, id, states, members, project?.identifier, project?.name)
            );
          })
        )
      ).flat();
      const workspaceTasks = unwrap<Record<string, unknown>[]>(workspaceTaskResponse.data).map((item) =>
        mapWorkspaceTask(item, members)
      );
      return [...projectIssues, ...workspaceTasks];
    },
  });
};
export const useTaskHistory = (enabled = true) => {
  const slug = useSlug();
  return useQuery({
    queryKey: ["task-history", slug],
    enabled: enabled && Boolean(slug),
    refetchInterval: 15_000,
    queryFn: async (): Promise<Issue[]> => {
      const { data } = await api.get<{
        project_issues: Record<string, unknown>[];
        workspace_tasks: Record<string, unknown>[];
      }>(`/api/workspaces/${slug}/tasks/history/`);
      return [
        ...data.project_issues.map((item) => mapIssue(item, String(item.project_id))),
        ...data.workspace_tasks.map((item) => mapWorkspaceTask(item, [])),
        // The supported TypeScript target predates Array.toSorted; this array is newly allocated.
        // eslint-disable-next-line unicorn/no-array-sort
      ].sort(
        (left, right) => (right.createdAt ?? "").localeCompare(left.createdAt ?? "") || left.id.localeCompare(right.id)
      );
    },
  });
};

export const useCreateIssue = (slug: string, projectId?: string) => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (
      payload: Pick<Issue, "name" | "priority"> & {
        targetDate?: string;
        assigneeId?: string;
        routingRuleId?: string;
      }
    ) => {
      const requestPayload = {
        name: payload.name,
        priority: payload.priority.toLowerCase(),
        target_date: payload.targetDate || null,
      };
      if (!projectId) {
        const response = await api.post(`/api/workspaces/${slug}/tasks/`, {
          ...requestPayload,
          assignee_id: payload.assigneeId,
        });
        return mapWorkspaceTask(response.data, []);
      }
      return mapIssue(
        (
          await api.post(`/api/workspaces/${slug}/projects/${projectId}/issues/`, {
            ...requestPayload,
            assignee_ids: payload.assigneeId ? [payload.assigneeId] : [],
            routing_rule_id: payload.routingRuleId || undefined,
          })
        ).data,
        projectId
      );
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["issues", slug] });
      client.invalidateQueries({ queryKey: ["task-history", slug] });
      toastSuccess("تغییرات با موفقیت انجام شد");
      client.invalidateQueries({ queryKey: ["notifications", slug] });
    },
    onError: (error) => toastError(error, "ساخت کار انجام نشد"),
  });
};
export const useUpdateIssueStatus = (slug: string) => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ issue, status, nativeValue }: { issue: Issue; status: Status; nativeValue?: string }) => {
      if (issue.scope === "workspace") {
        const rawStatus = {
          Todo: "todo",
          "In Progress": "in_progress",
          Review: "review",
          Done: "done",
          Blocked: "blocked",
        }[status];
        const { data } = await api.patch(`/api/workspaces/${slug}/tasks/${issue.id}/`, {
          status: nativeValue || rawStatus,
          revision: issue.revision,
        });
        return mapWorkspaceTask(data, []);
      }
      const known =
        nativeValue && issue.statusOptions?.some((option) => option.id === nativeValue && option.status === status);
      const target = known
        ? { id: nativeValue }
        : projectStateForStatus(
            unwrap<Record<string, unknown>[]>(
              (await api.get(`/api/workspaces/${slug}/projects/${issue.projectId}/states/`)).data
            ).map(mapState),
            status,
            nativeValue
          );
      if (!target)
        throw new Error(
          `پروژهٔ «${issue.projectName || issue.projectIdentifier}» وضعیتی از نوع «${statusFa[status]}» ندارد؛ در تنظیمات پروژه، بخش وضعیت‌ها، آن را اضافه کنید یا کار را به ستون دیگری ببرید.`
        );
      const path = `/api/workspaces/${slug}/projects/${issue.projectId}/issues/${issue.id}/`;
      await api.patch(path, {
        state_id: target.id,
        revision: issue.revision,
      });
      const { data } = await api.get(path);
      return mapIssue(data, issue.projectId || "");
    },
    onMutate: async ({ issue, status, nativeValue }) => {
      await client.cancelQueries({ queryKey: ["issues", slug] });
      const snapshots = client.getQueriesData<unknown>({ queryKey: ["issues", slug] });
      // Project boards group cards by state id, so move that too or the card snaps back until refetch.
      const moved =
        issue.scope === "project" && nativeValue
          ? {
              status,
              ...(WORK_STATUS_LABELS[nativeValue] ? {} : { stateId: nativeValue, statusCode: nativeValue }),
              statusLabel:
                WORK_STATUS_LABELS[nativeValue] ||
                issue.statusOptions?.find((option) => option.id === nativeValue)?.title,
            }
          : issue.scope === "workspace" && nativeValue
            ? { status, statusCode: nativeValue, statusLabel: WORK_STATUS_LABELS[nativeValue] }
            : { status };
      client.setQueriesData<unknown>({ queryKey: ["issues", slug] }, (old: unknown) =>
        updateCachedWork(old, issue.id, (item) => ({ ...item, ...moved }))
      );
      const optimistic = client.getQueriesData<unknown>({ queryKey: ["issues", slug] });
      return { snapshots, optimistic };
    },
    onError: (error, variables, context) => {
      context?.snapshots.forEach(([key, value], index) =>
        client.setQueryData(key, (current: unknown) =>
          rollbackCachedWork(current, value, context.optimistic[index]?.[1], variables.issue.id)
        )
      );
      toastError(error, "تغییر وضعیت ذخیره نشد");
    },
    onSuccess: (final) => {
      client.setQueriesData<unknown>({ queryKey: ["issues", slug] }, (old: unknown) => reconcileCachedWork(old, final));
      toastSuccess("تغییرات با موفقیت انجام شد");
    },
    onSettled: () => {
      // Refresh record data without refetching unchanged table/form definitions.
      // Only the visible work queries determine when this edit is settled.
      void Promise.all([
        client.invalidateQueries({ queryKey: ["notifications", slug] }),
        client.invalidateQueries({
          predicate: ({ queryKey }) =>
            queryKey[0] === "entity-engine" &&
            queryKey[1] === slug &&
            ["record", "schema", "surface-values", "surface-labels"].includes(String(queryKey[2])),
        }),
        client.invalidateQueries({ queryKey: ["task-history", slug] }),
        client.invalidateQueries({ queryKey: ["dashboard-team", slug] }),
        client.invalidateQueries({ queryKey: ["dashboard-team-detail", slug] }),
        client.invalidateQueries({ queryKey: ["workflow-record", slug] }),
        client.invalidateQueries({ queryKey: ["workflow-inbox", slug] }),
        client.invalidateQueries({ queryKey: ["ticket-core", slug] }),
      ]).catch(() => undefined);
      return client.invalidateQueries({ queryKey: ["issues", slug] });
    },
  });
};
export const useDeleteIssue = (slug: string) => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (issue: Issue) =>
      issue.scope === "workspace"
        ? api.delete(`/api/workspaces/${slug}/tasks/${issue.id}/`)
        : api.delete(`/api/workspaces/${slug}/projects/${issue.projectId}/issues/${issue.id}/`),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["issues", slug] });
      client.invalidateQueries({ queryKey: ["task-history", slug] });
      toastSuccess("کار حذف شد");
    },
    onError: (error) => toastError(error, "حذف کار انجام نشد"),
  });
};
export const useReassignIssue = (slug: string) => {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ issue, assigneeId }: { issue: Issue; assigneeId: string }) =>
      api.post(`/api/workspaces/${slug}/tickets/${issue.id}/refer/`, {
        user_id: assigneeId,
        reason: "",
        revision: issue.revision,
      }),
    onMutate: async ({ issue, assigneeId }) => {
      const candidates = client
        .getQueriesData<unknown>({ queryKey: ["members", slug] })
        .flatMap(([, data]) => (Array.isArray(data) ? data : []));
      const assignee = candidates.find(
        (candidate): candidate is Member => candidate?.id === assigneeId && typeof candidate.displayName === "string"
      );
      if (!assignee) return undefined;
      await client.cancelQueries({ queryKey: ["issues", slug] });
      const snapshots = client.getQueriesData<unknown>({ queryKey: ["issues", slug] });
      client.setQueriesData<unknown>({ queryKey: ["issues", slug] }, (data: unknown) =>
        updateCachedWork(data, issue.id, (row) => ({ ...row, assignee, assignees: [assignee] }))
      );
      return { snapshots, optimistic: client.getQueriesData<unknown>({ queryKey: ["issues", slug] }) };
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["issues", slug] });
      client.invalidateQueries({ queryKey: ["task-history", slug] });
      toastSuccess("تیکت ارجاع شد");
      client.invalidateQueries({ queryKey: ["entity-engine", slug] });
      client.invalidateQueries({ queryKey: ["ticket-core", slug] });
      client.invalidateQueries({ queryKey: ["ticket-history", slug] });
      client.invalidateQueries({ queryKey: ["workflow-record", slug] });
      client.invalidateQueries({ queryKey: ["workflow-inbox", slug] });
      client.invalidateQueries({ queryKey: ["dashboard-team", slug] });
      client.invalidateQueries({ queryKey: ["notifications", slug] });
    },
    onError: (error, variables, context) => {
      context?.snapshots.forEach(([key, value], index) =>
        client.setQueryData(key, (current: unknown) =>
          rollbackCachedWork(current, value, context.optimistic[index]?.[1], variables.issue.id)
        )
      );
      toastError(error, "انتقال کار انجام نشد");
    },
  });
};
