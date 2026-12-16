import { MutationCache, QueryClient } from "@tanstack/react-query";
import { isCancel } from "axios";

/** Every business mutation can change a report, including writes from custom entity forms. */
export function createCrmQueryClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        gcTime: 60_000,
        refetchOnWindowFocus: false,
        refetchIntervalInBackground: false,
        retry: (count, error) => {
          const status = (error as { response?: { status?: number } })?.response?.status;
          return !isCancel(error) && count < 1 && (!status || status >= 500);
        },
      },
    },
    mutationCache: new MutationCache({
      onSuccess: () =>
        client.invalidateQueries({
          predicate: (query) => ["report-run", "report-catalog"].includes(String(query.queryKey[0])),
          refetchType: "active",
        }),
    }),
  });
  return client;
}
