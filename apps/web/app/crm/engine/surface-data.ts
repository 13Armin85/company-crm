import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { useEngineSlug, enginePath } from "./api";

import { identifierBatches, mergeSurfaceData } from "./table-values";
import type { SurfaceData } from "./table-values";

export function useSurfaceValues(code: string, ids: string[], columns?: string[]) {
  const query = useSurfaceData(code, ids, columns);
  return { ...query, data: query.data?.values };
}

export function useSurfaceData(code: string, ids: string[], columns?: string[], includeLabels = false) {
  const slug = useEngineSlug();
  // eslint-disable-next-line unicorn/no-array-sort -- Sort a private copy for browsers without toSorted.
  const key = [...new Set(ids)].sort().join(",");
  // Keep the full-record cache separate from the table's smaller projection.
  // oxlint-disable-next-line unicorn/no-array-sort -- Sort a private copy for ES2022 browsers.
  const projection = columns ? [...new Set(columns)].sort().join(",") : undefined;
  return useQuery({
    queryKey: [
      "entity-engine",
      slug,
      "surface-values",
      code,
      key,
      ...(projection ? [projection] : []),
      ...(includeLabels ? ["labels"] : []),
    ],
    enabled: Boolean(slug && key && code),
    queryFn: async ({ signal }): Promise<SurfaceData> => {
      const batches = identifierBatches(key.split(","));
      const responses = await Promise.all(
        batches.map(
          async (batch) =>
            (
              await api.get(`${enginePath(slug)}/surfaces/${code}/values/`, {
                params: {
                  ids: batch.join(","),
                  columns: projection,
                  ...(includeLabels ? { include_labels: true } : {}),
                },
                signal,
              })
            ).data as SurfaceData
        )
      );
      return mergeSurfaceData(responses);
    },
  });
}
