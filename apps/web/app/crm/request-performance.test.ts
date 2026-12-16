import { QueryClient, QueryObserver } from "@tanstack/react-query";
import type { QueryObserverOptions } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  client: undefined as unknown as QueryClient,
  options: {} as QueryObserverOptions,
  get: vi.fn(),
  post: vi.fn(),
  result: undefined as unknown,
}));
vi.mock("@tanstack/react-query", async (original) => ({
  ...(await original<object>()),
  useQuery: (options: QueryObserverOptions) => {
    state.options = options;
    return state.result ?? options;
  },
  useQueryClient: () => state.client,
  useMutation: (options: unknown) => options,
}));
vi.mock("./api/client", async (original) => ({
  ...(await original<object>()),
  api: { get: state.get, post: state.post },
  useSlug: () => "company",
}));
vi.mock("./store", () => ({
  useUIStore: Object.assign(
    (select: (store: { workspaceSlug: string }) => unknown) => select({ workspaceSlug: "company" }),
    { getState: () => ({ toast: vi.fn() }) }
  ),
}));
import { useCurrentUser } from "./api/user";
import { useMembers } from "./api/workspace";
import { useProjects } from "./api/projects";
import { useDashboard, useWidgetData } from "./dashboard/api";
import type { DashboardWidget } from "./dashboard/types";
import { useAccess } from "./access/api";
import { engineMutationKeys, useEngineMutation } from "./engine/api";
import { createCrmQueryClient } from "./report-cache";

beforeEach(() => {
  state.client?.clear();
  state.client = createCrmQueryClient();
  state.get.mockReset().mockResolvedValue({ data: { id: "person", permissions: ["Issue.Edit"] } });
  state.post.mockReset().mockResolvedValue({ data: { value: 42 } });
  state.result = undefined;
});

describe("bounded page requests", () => {
  it("reuses widget data while moving/resizing and refreshes when its data settings change", async () => {
    const widget: DashboardWidget = {
      id: "counter",
      type: "counter",
      x: 0,
      y: 0,
      w: 2,
      h: 2,
      config: { entity: "ticket", operation: "count" },
    };
    for (let position = 0; position < 20; position++) {
      useWidgetData({ ...widget, x: position, y: position, w: position + 1, title: `Title ${position}` });
      // eslint-disable-next-line no-await-in-loop
      await state.client.fetchQuery(state.options);
    }
    expect(state.post).toHaveBeenCalledTimes(1);
    expect(state.post.mock.calls[0][2].signal).toBeInstanceOf(AbortSignal);
    useWidgetData({
      ...widget,
      config: { ...widget.config, filter: { field: "priority", op: "eq", value: "urgent" } },
    });
    await state.client.fetchQuery(state.options);
    expect(state.post).toHaveBeenCalledTimes(2);
    state.client.clear();
  });
  it("shares identity between row controls mounting one after another", async () => {
    useCurrentUser();
    for (let row = 0; row < 100; row++) {
      const observer = new QueryObserver(state.client, state.options);
      const stop = observer.subscribe(() => {});
      // Sequential mounts reproduce rows appearing after the first request completed.
      // eslint-disable-next-line no-await-in-loop
      await state.client.fetchQuery(state.options);
      stop();
    }
    expect(state.get).toHaveBeenCalledTimes(1);
    state.client.clear();
  });

  it("shares workspace members across concurrently loaded project directories", async () => {
    state.get.mockImplementation(async (path: string) => ({
      data:
        path.endsWith("/projects/a/members/") || path.endsWith("/projects/b/members/")
          ? [{ id: "membership", member: "person" }]
          : [{ id: "person", display_name: "Member" }],
    }));
    useMembers(undefined, "a");
    const first = state.client.fetchQuery(state.options);
    useMembers(undefined, "b");
    const second = state.client.fetchQuery(state.options);
    useMembers();
    const directory = state.client.fetchQuery(state.options);
    const results = await Promise.all([first, second, directory]);
    expect(results).toHaveLength(3);
    expect(state.get.mock.calls.filter(([url]) => url === "/api/workspaces/company/members/")).toHaveLength(1);
    expect(state.get).toHaveBeenCalledTimes(3);
    state.client.clear();
  });

  it("does not poll project directories or dashboard configuration", () => {
    useProjects();
    expect(state.options.refetchInterval).toBeUndefined();
    useDashboard();
    expect(state.options.refetchInterval).toBeUndefined();
    state.client.clear();
  });

  it("keeps unchanged permission responses from rerendering subscribed rows", async () => {
    useAccess();
    const observer = new QueryObserver(state.client, state.options);
    const stop = observer.subscribe(() => {});
    await state.client.fetchQuery(state.options);
    const before = observer.getCurrentResult().data as { can: (code: string) => boolean };
    state.client.setQueryData(state.options.queryKey!, { id: "person", permissions: ["Issue.Edit"] });
    expect(observer.getCurrentResult().data).toBe(before);
    state.client.setQueryData(state.options.queryKey!, { id: "person", permissions: [] });
    const after = observer.getCurrentResult().data as typeof before;
    expect(after.can("Issue.Edit")).toBe(false);
    expect(after).not.toBe(before);
    stop();
    state.client.clear();
  });

  it("does not subscribe permission consumers to polling timestamps or fetching flags", async () => {
    useAccess();
    const options = state.options;
    await state.client.fetchQuery(options);
    const observer = new QueryObserver(state.client, options);
    const changed = vi.fn();
    const stop = observer.subscribe(changed);
    state.result = observer.trackResult(observer.getCurrentResult());
    useAccess();
    changed.mockClear();
    await state.client.fetchQuery({ ...options, staleTime: 0 });
    expect(changed).not.toHaveBeenCalled();
    state.client.setQueryData(options.queryKey!, { id: "person", permissions: [] });
    expect(changed).toHaveBeenCalledOnce();
    stop();
    state.result = undefined;
    state.client.clear();
  });

  it("does not reload unrelated configuration after an ordinary work record edit", () => {
    for (const adapter of ["", "ticket", "task"]) {
      const keys = engineMutationKeys("entities/configured-type/records/record-id/", adapter);
      expect(keys).toEqual(expect.arrayContaining(["issues", "entity-engine", "ticket-core"]));
      expect(keys).not.toContain("workspace-access");
      expect(keys).not.toContain("crm-navigation");
    }
    for (const adapter of [undefined, "user", "unit", "project", "leave"])
      expect(engineMutationKeys("entities/configured-type/records/record-id/", adapter)).toContain("workspace-access");
    expect(engineMutationKeys("definitions/fields/field-id/", "ticket")).toContain("crm-navigation");
    expect(engineMutationKeys("entities/configured-type/records/record-id/", "ticket")).toContain("projects");
  });
  it("invalidates work data while preserving unchanged form and table definitions", () => {
    state.client.setQueryData(["entity-engine", "company", "catalog", "catalog/"], {
      entities: [{ code: "ticket", adapter: "ticket" }],
    });
    const surface = ["entity-engine", "company", "surface", "surfaces/ticket/"];
    const values = ["entity-engine", "company", "surface-values", "ticket", "row"];
    state.client.setQueryData(surface, { revision: 1 });
    state.client.setQueryData(values, { title: "Before edit" });
    const mutation = useEngineMutation() as unknown as {
      onSuccess: (result: unknown, variables: { path: string }) => void;
    };
    mutation.onSuccess({}, { path: "entities/ticket/records/row/" });
    expect(state.client.getQueryState(surface)?.isInvalidated).toBe(false);
    expect(state.client.getQueryState(values)?.isInvalidated).toBe(true);
    mutation.onSuccess({}, { path: "definitions/fields/field/" });
    expect(state.client.getQueryState(surface)?.isInvalidated).toBe(true);
    state.client.clear();
  });
});
