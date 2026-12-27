import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCurrentUser } from "./api/user";
import { useAccess } from "./access/api";
import { tableAccessScope } from "./table-cache";
import { api } from "./api/client";
import { useUIStore } from "./store";

export const PAGE_SIZES = [10, 25, 50, 100] as const;

export interface PageEnvelope<T> {
  results: T[];
  count: number;
  page: number;
  page_size: number;
  pages: number;
}

/** Waits until typing pauses so every keystroke does not hit the server. */
export const SEARCH_DELAY = 400;

/** Search may retain results only inside the same authenticated workspace/source. */
export const canKeepSearchResults = (
  previousKey: readonly unknown[] | undefined,
  source: string,
  slug: string | undefined
) => Boolean(slug) && previousKey?.[0] === source && previousKey[1] === slug;

export function useDebouncedValue<T>(value: T, delay = SEARCH_DELAY) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

/** Page and page size for one table; the size is remembered per table in this browser. */
export function useTablePaging(table: string, resetKey: unknown) {
  const storageKey = `crm-page-size:${table}`;
  const reset = JSON.stringify(resetKey);
  const [pageState, setPageState] = useState({ page: 1, reset });
  const page = pageState.reset === reset ? pageState.page : 1;
  const [pageSize, setPageSizeState] = useState<number>(() => {
    try {
      const stored = Number(localStorage.getItem(storageKey));
      return (PAGE_SIZES as readonly number[]).includes(stored) ? stored : 25;
    } catch {
      return 25;
    }
  });
  // Reset immediately, so changing a tab never requests the previous page first.
  useEffect(() => setPageState((previous) => (previous.reset === reset ? previous : { page: 1, reset })), [reset]);
  const setPage = (next: number) => setPageState({ page: next, reset });
  return {
    page,
    pageSize,
    setPage,
    setPageSize: (size: number) => {
      setPageSizeState(size);
      setPage(1);
      try {
        localStorage.setItem(storageKey, String(size));
      } catch {
        /* Private mode: the size lasts for this visit only. */
      }
    },
  };
}

export type TableParams = Record<string, string | number | boolean | string[] | undefined | null>;
type Params = TableParams;

/** Never keep another workspace's rows visible during a workspace switch. */
export function canKeepTablePage(
  previousKey: readonly unknown[] | undefined,
  key: string,
  slug: string,
  view?: unknown,
  workGroup?: unknown,
  projectIds?: unknown,
  ticketTypes?: unknown,
  accessScope?: string,
  params?: Params
) {
  if (previousKey?.[0] !== key || previousKey[1] !== slug) return false;
  if (previousKey[6] !== accessScope) return false;
  const previousParams = previousKey[3] as Params | undefined;
  if (params && JSON.stringify(previousParams) !== JSON.stringify(tableQueryParams(params))) return false;
  return (
    previousParams?.view === view &&
    previousParams?.work_group === workGroup &&
    previousParams?.project_ids === projectIds &&
    previousParams?.ticket_types === ticketTypes
  );
}

export const tableQueryParams = (params: Params) =>
  Object.fromEntries(
    Object.entries(params)
      .filter(
        ([, value]) => value !== undefined && value !== null && value !== "" && !(Array.isArray(value) && !value.length)
      )
      .map(([key, value]) => [key, Array.isArray(value) ? value.join(",") : String(value)])
  );

/** One server page of a table; the previous page stays on screen while the next one loads. */
export function usePagedTable<Row, Mapped = Row, Extra extends object = object>(options: {
  key: string;
  path: (slug: string) => string;
  params: Params;
  page: number;
  pageSize: number;
  enabled?: boolean;
  refetchInterval?: number;
  staleTime?: number;
  refetchOnWindowFocus?: boolean;
  map?: (rows: Row[], envelope: PageEnvelope<Row> & Extra) => Mapped[] | Promise<Mapped[]>;
}) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const client = useQueryClient();
  const user = useCurrentUser(),
    access = useAccess(slug);
  const scope = tableAccessScope(user.data?.id, access.data);
  const paramsSignature = JSON.stringify(tableQueryParams(options.params));
  const query = useMemo(() => JSON.parse(paramsSignature) as Record<string, string>, [paramsSignature]);
  const loader = useRef(options);
  loader.current = options;
  const loadPage = useCallback(
    async (page: number, signal: AbortSignal) => {
      const { path, map } = loader.current;
      const envelope = (
        await api.get<PageEnvelope<Row> & Extra>(path(slug), {
          params: { ...query, page, page_size: options.pageSize },
          signal,
        })
      ).data;
      const rows = map ? await map(envelope.results, envelope) : (envelope.results as unknown as Mapped[]);
      return { ...envelope, rows };
    },
    [slug, query, options.pageSize]
  );
  const data = useQuery<PageEnvelope<Row> & Extra & { rows: Mapped[] }>({
    queryKey: [options.key, slug, "page", query, options.page, options.pageSize, scope],
    enabled: Boolean(slug && scope) && options.enabled !== false,
    staleTime: options.staleTime ?? 5_000,
    gcTime: 60_000,
    retry: false,
    refetchOnWindowFocus: options.refetchOnWindowFocus ?? false,
    refetchInterval: options.refetchInterval ?? false,
    refetchIntervalInBackground: false,
    placeholderData: (previous, previousQuery) =>
      canKeepTablePage(
        previousQuery?.queryKey,
        options.key,
        slug,
        query.view,
        query.work_group,
        query.project_ids,
        query.ticket_types,
        scope,
        options.params
      )
        ? previous
        : undefined,
    queryFn: ({ signal }) => loadPage(options.page, signal),
  });
  useEffect(() => {
    const old = {
      predicate: (entry: { queryKey: readonly unknown[] }) => {
        if (entry.queryKey[2] === "page") return entry.queryKey[1] !== slug || entry.queryKey[6] !== scope;
        const last = entry.queryKey.at(-1);
        return (
          entry.queryKey[0] === "entity-engine" &&
          entry.queryKey[2] === "surface-values" &&
          last != null &&
          typeof last === "object" &&
          "table_scope" in last &&
          (entry.queryKey[1] !== slug || last.table_scope !== scope)
        );
      },
    };
    const obsolete = client.getQueryCache().findAll(old);
    for (const entry of obsolete) void client.cancelQueries({ queryKey: entry.queryKey, exact: true });
    client.removeQueries({ predicate: (entry) => obsolete.includes(entry) });
  }, [client, slug, scope]);
  useEffect(() => {
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } })
      .connection;
    if (
      !scope ||
      options.enabled === false ||
      options.staleTime === 0 ||
      !data.data ||
      data.isPlaceholderData ||
      data.isFetching ||
      data.data.page >= data.data.pages ||
      query.counts_only === "true" ||
      document.hidden ||
      connection?.saveData ||
      /(^|-)2g$/.test(connection?.effectiveType || "")
    )
      return;
    // At most one following page, only after the current page settles.
    const nextKey = [options.key, slug, "page", query, options.page + 1, options.pageSize, scope] as const;
    const timer = window.setTimeout(() => {
      void client.prefetchQuery({
        queryKey: nextKey,
        staleTime: 5_000,
        gcTime: 60_000,
        retry: false,
        queryFn: ({ signal }) => loadPage(options.page + 1, signal),
      });
    }, 250);
    return () => {
      window.clearTimeout(timer);
      // Allow the following page to subscribe before cancelling an obsolete prefetch.
      queueMicrotask(() => {
        const next = client.getQueryCache().find({ queryKey: nextKey, exact: true });
        if (next && !next.getObserversCount()) void client.cancelQueries({ queryKey: nextKey, exact: true });
      });
    };
  }, [
    client,
    slug,
    scope,
    query,
    loadPage,
    options.key,
    options.page,
    options.pageSize,
    options.enabled,
    options.staleTime,
    data.data,
    data.isFetching,
    data.isPlaceholderData,
  ]);
  return data;
}
