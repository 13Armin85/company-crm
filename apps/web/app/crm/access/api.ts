import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage, invalidateOrganizationAccess } from "../api";
import { useUIStore } from "../store";
import type { Absence, EffectiveAccess, PermissionException } from "./types";

type AccessPayload = Omit<EffectiveAccess, "can">;
const selectAccess = (data: AccessPayload): EffectiveAccess => {
  const permissions = new Set(data.permissions);
  return { ...data, can: (code) => permissions.has(code) };
};

export const useAccess = (providedSlug?: string) => {
  const slug = useUIStore((state) => providedSlug || state.workspaceSlug);
  const query = useQuery({
    queryKey: ["workspace-access", slug],
    enabled: Boolean(slug),
    retry: false,
    // Components mounting together share one request; polling and focus still refresh revoked access.
    staleTime: 10_000,
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
    queryFn: async ({ signal }): Promise<AccessPayload> =>
      (await api.get<AccessPayload>(`/api/workspaces/${slug}/access/me/`, { signal })).data,
    // Keep equal permission responses equal; a fresh function in queryFn used
    // to rerender every subscribed table row on each permission poll.
    select: selectAccess,
  });
  // Spreading the tracked query result subscribes every row to polling-only
  // changes such as isFetching/dataUpdatedAt. Expose the state consumers use.
  return {
    data: query.isError ? undefined : query.data,
    error: query.error,
    isPending: query.isPending,
    isLoading: query.isLoading,
    isError: query.isError,
    refetch: query.refetch,
  };
};

export const useUserAccess = (userId: string, enabled: boolean) => {
  const slug = useUIStore((state) => state.workspaceSlug);
  return useQuery({
    queryKey: ["user-effective-access", slug, userId],
    enabled: Boolean(slug && userId) && enabled,
    queryFn: async ({ signal }) =>
      (
        await api.get<Omit<EffectiveAccess, "can">>(
          `/api/workspaces/${slug}/organization/users/${userId}/effective-permissions/`,
          { signal }
        )
      ).data,
  });
};

export const useUserExceptions = (userId: string, enabled: boolean) => {
  const slug = useUIStore((state) => state.workspaceSlug);
  return useQuery({
    queryKey: ["user-exceptions", slug, userId],
    enabled: Boolean(slug && userId) && enabled,
    queryFn: async ({ signal }) =>
      (
        await api.get<PermissionException[]>(`/api/workspaces/${slug}/organization/users/${userId}/exceptions/`, {
          signal,
        })
      ).data,
  });
};

export const useAccessMutation = () => {
  const client = useQueryClient();
  const slug = useUIStore((state) => state.workspaceSlug) ?? "";
  return useMutation({
    mutationFn: ({
      path,
      method = "post",
      body,
    }: {
      path: string;
      method?: "post" | "put" | "patch" | "delete";
      body?: unknown;
    }) => api.request({ url: `/api/workspaces/${slug}/organization/${path}`, method, data: body }),
    onSuccess: async () => {
      await invalidateOrganizationAccess(client, slug);
      useUIStore.getState().toast("تغییرات با موفقیت انجام شد");
    },
    onError: (error) => useUIStore.getState().toast(errorMessage(error, "ذخیره تغییرات انجام نشد"), "error"),
  });
};

export const useAbsences = (enabled: boolean) => {
  const slug = useUIStore((state) => state.workspaceSlug);
  return useQuery({
    queryKey: ["absences", slug],
    enabled: Boolean(slug) && enabled,
    queryFn: async () =>
      (
        await api.get<{
          absences: Absence[];
          manageable_user_ids: string[];
          delegations: {
            unit_id: string;
            unit_name: string;
            manager_id: string;
            manager_name: string;
            user_id: string;
            user_name: string;
            reason: string;
            ends_at: string;
          }[];
        }>(`/api/workspaces/${slug}/organization/absences/`)
      ).data,
  });
};

export const useDelegates = (unitId?: string) => {
  const slug = useUIStore((state) => state.workspaceSlug);
  return useQuery({
    queryKey: ["delegates", slug, unitId],
    enabled: Boolean(slug && unitId),
    queryFn: async () =>
      (
        await api.get<{
          delegates: { id: string; user_id: string; name: string; priority: number }[];
          active_delegation: { user_id: string; reason: string; ends_at: string } | null;
        }>(`/api/workspaces/${slug}/organization/units/${unitId}/delegates/`)
      ).data,
  });
};
