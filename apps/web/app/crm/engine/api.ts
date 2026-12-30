import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { EntityFormSchema, FieldConfig, FieldKind, FormLayoutSchema, FormValues } from "@plane/ui";
import { api, errorMessage } from "../api";
import { useUIStore } from "../store";
import type { BusinessChoices } from "../choice-label-context";

export interface EntityDefinition {
  design_capabilities?: { form: boolean; table: boolean; workflow: boolean };
  id: string;
  code: string;
  title: string;
  icon: string;
  description: string;
  is_active: boolean;
  parent: string | null;
  adapter: string;
  title_field: string;
  numbering: { prefix?: string; padding?: number };
  record_permissions: Record<string, string>;
  navigation_category?: string;
  navigation_order?: number;
  internal_correspondence?: boolean;
  correspondence?: { description?: string; state: string };
  can_create?: boolean;
  ticket_type_order?: number | null;
  ticket_type_default?: boolean;
  page_management?: {
    can_manage: boolean;
    can_delete: boolean;
    can_archive: boolean;
    can_restore?: boolean;
    delete_blockers: string[];
  };
}
export interface LookupDefinition {
  id: string;
  code: string;
  title: string;
  description: string;
  is_active: boolean;
  is_system: boolean;
}
export interface LookupOptionDefinition {
  id: string;
  category: string;
  code: string;
  title: string;
  color: string;
  icon: string;
  position: number;
  is_default: boolean;
  is_active: boolean;
  parent: string | null;
}
export interface FieldDefinition {
  choices?: { id: string; title: string }[];
  id: string;
  code: string;
  title: string;
  kind: FieldKind;
  help_text: string;
  placeholder: string;
  config: FieldConfig;
  lookup: string | null;
  relation_entity: string | null;
  is_active: boolean;
  used_at: string | null;
  hidden_from_form: boolean;
  show_in_summary: boolean;
  searchable: boolean;
  filterable: boolean;
  table_visible: boolean;
}
export interface Catalog {
  choice_labels?: BusinessChoices;
  entities: EntityDefinition[];
  field_kinds: { code: FieldKind; title: string }[];
  templates: { code: string; title: string }[];
}
export interface FormDefinition {
  locked_fields?: string[];
  draft: FormLayoutSchema;
  revision: number;
  published: FormLayoutSchema | null;
  versions: { id: string; number: number; created_at: string; created_by_id: string | null; change_note: string }[];
}
export interface EngineRecord {
  warnings?: import("./duplicate-feedback").DuplicateDetail[];
  id: string;
  entity: string;
  subtype: string | null;
  title: string;
  number: string;
  values: FormValues;
  revision: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  can_edit: boolean;
  can_deactivate?: boolean;
  can_delete: boolean;
  native_url: string | null;
  relation_data?: Record<string, { id: string; data: Record<string, unknown> }[]>;
}
export interface EnginePage {
  results: EngineRecord[];
  count: number;
  page: number;
  page_size: number;
}
export interface AuditEvent {
  id: string;
  type: string;
  field: string;
  before: unknown;
  after: unknown;
  actor: string;
  at: string;
  metadata: Record<string, unknown>;
}

export const enginePath = (slug: string) => `/api/workspaces/${slug}/engine`;
export const useEngineSlug = () => useUIStore((state) => state.workspaceSlug) || "";
export function useEngineQuery<T>(key: string, path: string, enabled = true) {
  const slug = useEngineSlug();
  return useQuery({
    queryKey: ["entity-engine", slug, key, path],
    enabled: Boolean(slug && enabled),
    staleTime: key === "catalog" || key === "schema" || key === "form" ? 30_000 : 5_000,
    queryFn: async ({ signal }): Promise<T> => (await api.get(`${enginePath(slug)}/${path}`, { signal })).data,
  });
}
export const useEngineCatalog = (designer = false) =>
  useEngineQuery<Catalog>("catalog", `catalog/${designer ? "?designer=true" : ""}`);
export const useEngineForm = (code: string, enabled = true) =>
  useEngineQuery<FormDefinition>("form", `forms/${code}/`, Boolean(code && enabled));
export const useEngineSchema = (code: string, subtype = "", record = "", surface?: "table") =>
  useEngineQuery<EntityFormSchema>(
    "schema",
    `entities/${code}/schema/?${new URLSearchParams({
      ...(subtype ? { subtype } : {}),
      ...(record ? { record } : {}),
      ...(surface ? { surface } : {}),
    })}`,
    Boolean(code)
  );
export const useEngineRecord = (code: string, id: string) =>
  useEngineQuery<EngineRecord>("record", `entities/${code}/records/${id}/`, Boolean(code && id));
export const useEngineDefinitions = <T>(kind: string, enabled = true) =>
  useEngineQuery<T[]>(kind, `definitions/${kind}/`, enabled);

const engineTargets: [RegExp, string][] = [
  [/(^|\/)unique-rules\//, "قانون یکتایی"],
  [/(^|\/)numbering-rules\//, "قانون شماره‌گذاری"],
  [/(^|\/)lookup-columns\//, "ستون‌های فهرست انتخابی"],
  [/(^|\/)related\//, "رکورد مرتبط"],
  [/(^|\/)records\//, "رکورد"],
  [/(^|\/)views\//, "نمای جدول"],
  [/(^|\/)import\//, "درون‌ریزی فایل"],
  [/(^|\/)exports\//, "خروجی گرفتن"],
  [/(^|\/)bulk\//, "ویرایش گروهی رکوردها"],
  [/(^|\/)presentation\//, "نمایش بخش"],
  [/^forms\//, "فرم"],
  [/^surfaces\/[^/]+\/fields\//, "فیلدهای فرم"],
  [/^surfaces\//, "صفحهٔ فرم"],
  [/^definitions\/fields\//, "تعریف فیلد"],
  [/^definitions\//, "تعریف"],
  [/^relations\//, "ارتباط بین بخش‌ها"],
  [/^users\/[^/]+\/password\//, "رمز عبور کاربر"],
  [/^users\/[^/]+\/membership\//, "عضویت کاربر"],
  [/^absences\//, "عدم حضور"],
  [/^settings\//, "تنظیمات"],
  [/^entities\//, "بخش"],
];

/** Name the failed engine request, e.g. "حذف قانون یکتایی انجام نشد", instead of a generic failure. */
export function engineActionLabel(path: string, method: "post" | "put" | "patch" | "delete" = "post"): string {
  const target = engineTargets.find(([pattern]) => pattern.test(path))?.[1] || "تغییرات";
  const verb = method === "delete" ? "حذف" : method === "post" ? "ثبت" : "ذخیرهٔ";
  return `${verb} ${target} انجام نشد`;
}

const engineMutationDependencies = [
  "entity-engine",
  "ticket-core",
  "ticket-history",
  "crm-navigation",
  "issues",
  "projects",
  "project",
  "absences",
  "task-history",
  "workspace-access",
  "organization-permissions",
  "report-catalog",
  "report-run",
  "portal-requests",
  "workflow-record",
  "workflow-inbox",
  "workflow-instances",
];

export function engineMutationKeys(path: string, adapter?: string): string[] {
  const recordWrite = /^entities\/[^/]+\/(?:records|bulk|import)\//.test(path);
  if (!recordWrite || adapter === undefined || !["", "ticket", "task"].includes(adapter))
    return engineMutationDependencies;
  return engineMutationDependencies.filter(
    (key) =>
      !["crm-navigation", "absences", "workspace-access", "organization-permissions"].includes(key) &&
      !(adapter === "" && ["projects", "project"].includes(key))
  );
}

export function useEngineMutation(successMessage = "تغییرات ذخیره شد") {
  const slug = useEngineSlug(),
    client = useQueryClient();
  return useMutation({
    mutationFn: async ({
      path,
      data,
      method = "post",
    }: {
      path: string;
      data?: unknown;
      method?: "post" | "put" | "patch" | "delete";
    }): Promise<unknown> => (await api.request({ url: `${enginePath(slug)}/${path}`, method, data })).data,
    onSuccess: (_result, variables) => {
      const code = /^entities\/([^/]+)\//.exec(variables.path)?.[1];
      const catalog = client.getQueryData<Catalog>(["entity-engine", slug, "catalog", "catalog/"]);
      const adapter = catalog?.entities.find((entity) => entity.code === code)?.adapter;
      const keys = engineMutationKeys(variables.path, adapter);
      const recordWrite = !keys.includes("workspace-access");
      for (const key of keys) {
        void client
          .invalidateQueries({
            queryKey: [key, slug],
            predicate: (query) =>
              !(
                recordWrite &&
                key === "entity-engine" &&
                ["catalog", "form", "surface"].includes(String(query.queryKey[2]))
              ),
          })
          .catch(() => {});
      }
      useUIStore.getState().toast(successMessage);
    },
    onError: (error, variables) =>
      useUIStore.getState().toast(errorMessage(error, engineActionLabel(variables.path, variables.method)), "error"),
  });
}

export function fieldErrors(error: unknown): Record<string, string> {
  const data = (error as { response?: { data?: Record<string, unknown> } })?.response?.data;
  if (!data || typeof data !== "object") return {};
  return Object.fromEntries(
    Object.entries(data).map(([key, value]) => [
      key,
      Array.isArray(value)
        ? value.map(String).join("، ")
        : typeof value === "string"
          ? value
          : "مقدار معتبر وارد کنید.",
    ])
  );
}
