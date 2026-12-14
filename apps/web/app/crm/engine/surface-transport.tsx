import type { OptionsLoader, SchemaField } from "@plane/ui";
import { api } from "../api";
import { enginePath, useEngineSlug } from "./api";
import { EngineRichText } from "./record-form";

export function useSurfaceTransport(code: string, record = "", engine = false) {
  const slug = useEngineSlug();
  const base = `${enginePath(slug)}/${engine ? "entities" : "surfaces"}/${code}`;
  const loadOptions: OptionsLoader = async (field, search, page, parent, selected, resolve) =>
    (
      await api.get(`${base}/options/${field.code}/`, {
        params: {
          search,
          page,
          parent,
          selected: selected?.join(","),
          resolve,
          page_size: resolve ? 100 : 30,
          subtype: (field as SchemaField & { options_subtype?: string }).options_subtype,
        },
      })
    ).data;
  return {
    loadOptions,
    uploadFile: async (field: SchemaField, file: File) => {
      const data = new FormData();
      data.append("file", file);
      return (await api.post(`${base}/files/${field.code}/`, data)).data;
    },
    fileHref: (field: SchemaField, id: string) =>
      `${engine ? `${enginePath(slug)}/entities/${code}` : base}/files/${field.code}/${id}/?${new URLSearchParams({ record, subtype: (field as SchemaField & { options_subtype?: string }).options_subtype || "" })}`,
    relationHref: (field: SchemaField, id: string) =>
      ["task", "ticket", "project", "leave"].includes(field.relation_entity || "")
        ? `/edit/${field.relation_entity}/${id}`
        : "#",
    renderRichText: (field: SchemaField, value: string, onChange: (value: string) => void, disabled: boolean) => (
      <EngineRichText field={field} value={value} onChange={onChange} disabled={disabled} />
    ),
  };
}
