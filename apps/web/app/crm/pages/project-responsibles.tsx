import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CompactMultiSelector } from "@plane/ui";
import { api, errorMessage } from "../api";
import { Button, Skeleton } from "../components";
import { ErrorNotice } from "../error-state";
import { useUIStore } from "../store";
import "../../../styles/project-responsibles.css";

type Responsibility = { responsible_ids: string[]; can_manage: boolean; options: { id: string; name: string }[] };

export function ProjectResponsibles({ projectId }: { projectId: string }) {
  const slug = useUIStore((state) => state.workspaceSlug);
  const client = useQueryClient();
  const [draft, setDraft] = useState<string[]>();
  const path = `/api/workspaces/${slug}/projects/${projectId}/responsibles/`;
  const query = useQuery({
    queryKey: ["project-responsibles", slug, projectId],
    enabled: Boolean(slug && projectId),
    queryFn: async ({ signal }): Promise<Responsibility> => (await api.get(path, { signal })).data,
  });
  const mutation = useMutation({
    mutationFn: async () => (await api.put(path, { responsible_ids: draft })).data as { responsible_ids: string[] },
    onSuccess: (saved) => {
      setDraft(undefined);
      client.setQueryData<Responsibility>(["project-responsibles", slug, projectId], (current) =>
        current ? { ...current, responsible_ids: saved.responsible_ids } : current
      );
      void client.invalidateQueries({ predicate: (item) => item.queryKey.includes(slug) });
      useUIStore.getState().toast("مسئولان پروژه ذخیره شدند", "success");
    },
    onError: (error) => useUIStore.getState().toast(errorMessage(error, "ذخیرهٔ مسئولان پروژه انجام نشد"), "error"),
  });
  if (query.isLoading) return <Skeleton rows={2} />;
  if (query.error) return <ErrorNotice message={errorMessage(query.error, "دریافت مسئولان پروژه انجام نشد")} />;
  if (!query.data) return null;
  const selected = draft ?? query.data.responsible_ids;
  return (
    <section className="panel project-responsibles" aria-label="مسئولان پروژه">
      <h2>مسئولان پروژه</h2>
      {query.data.can_manage && <p>ابتدا فرد را به اعضای پروژه اضافه کنید، سپس مسئول پروژه را انتخاب کنید.</p>}
      {query.data.can_manage ? (
        <div className="project-responsibles-editor">
          <CompactMultiSelector
            label="مسئولان پروژه"
            selected={selected}
            onChange={setDraft}
            disabled={mutation.isPending}
            options={query.data.options.map((user) => ({ id: user.id, title: user.name }))}
          />
          <Button disabled={mutation.isPending || !draft} onClick={() => mutation.mutate()}>
            ذخیرهٔ مسئولان
          </Button>
        </div>
      ) : (
        <p>
          {query.data.options
            .filter((user) => selected.includes(user.id))
            .map((user) => user.name)
            .join("، ") || "مسئولی تعیین نشده است"}
        </p>
      )}
    </section>
  );
}
