import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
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
  ticketTypes?: unknown
) {
  if (previousKey?.[0] !== key || previousKey[1] !== slug) return false;
  const previousParams = previousKey[3] as Params | undefined;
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
  map?: (rows: Row[], envelope: PageEnvelope<Row> & Extra) => Mapped[] | Promise<Mapped[]>;
}) {
  const slug = useUIStore((state) => state.workspaceSlug) || "";
  const query = tableQueryParams(options.params);
  return useQuery<PageEnvelope<Row> & Extra & { rows: Mapped[] }>({
    queryKey: [options.key, slug, "page", query, options.page, options.pageSize],
    enabled: Boolean(slug) && options.enabled !== false,
    staleTime: 5_000,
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
        query.ticket_types
      )
        ? previous
        : undefined,
    queryFn: async ({ signal }) => {
      const envelope = (
        await api.get<PageEnvelope<Row> & Extra>(options.path(slug), {
          params: { ...query, page: options.page, page_size: options.pageSize },
          signal,
        })
      ).data;
      const rows = options.map
        ? await options.map(envelope.results, envelope)
        : (envelope.results as unknown as Mapped[]);
      return { ...envelope, rows };
    },
  });
}
