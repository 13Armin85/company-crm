import { ScrollableTable } from "@plane/ui";
import { ErrorNotice } from "../error-state";
import { Children, cloneElement, isValidElement, useContext, useEffect, useState } from "react";
import type { CSSProperties, FormEvent, FormHTMLAttributes, ReactElement, ReactNode } from "react";
import { QueryClientContext, useIsFetching, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { Settings2 } from "lucide-react";
import { MainTableGrid } from "./main-table-grid";
import type { GridExportOptions } from "./main-table-grid";
import { canonicalSurfaceColumn, canonicalSurfaceColumns } from "./column-aliases";
import { SchemaDrivenForm, validateSchemaValues, fieldVisible } from "@plane/ui";
import type {
  EntityFormSchema,
  FieldBinding,
  FormValues,
  SchemaField,
  OptionsLoader,
  SchemaOption,
  FormLayoutSchema,
} from "@plane/ui";
import { api, errorMessage, useWorkspaceAccess, useCurrentUser } from "../api";
import { useUIStore } from "../store";
import { useEngineQuery, useEngineSlug, enginePath } from "./api";
import { EngineRichText } from "./record-form";
import { persianDate, plainText } from "../utils";
import { RecordSummaryDrawer } from "./record-drawer";
import { AutoScrollText } from "../auto-scroll-text";
import {
  MAIN_TABLE_TAB,
  TableTabPicker,
  useLocalTabs,
  useTabColumnChoices,
  useVisibleTableTabs,
} from "./table-tab-picker";

export interface NativeField {
  code: string;
  title: string;
  kind: SchemaField["kind"];
  required: boolean;
  locked: boolean;
  lock_reason?: string;
  hidden?: boolean;
  placeholder?: string;
  help_text?: string;
  aliases: string[];
}
export interface SurfaceDefinition {
  form_columns?: 1 | 2 | 3;
  native: Record<
    string,
    { required?: boolean; hidden?: boolean; title?: string; placeholder?: string; help_text?: string }
  >;
  fields: FieldBinding[];
  columns: string[];
  table_tabs?: { id: string; title: string; columns: string[] }[];
}
export interface SurfaceSchema {
  workflow_targets?: { code: string; title: string }[];
  form_columns?: 1 | 2 | 3 | null;
  code: string;
  title: string;
  path: string;
  engine: string | null;
  presentation_only?: boolean;
  revision: number;
  definition: SurfaceDefinition;
  native_fields: NativeField[];
  native_columns: string[];
  engine_fields: (SchemaField & { options_surface?: string })[];
  table_fields?: (SchemaField & { options_surface?: string })[];
  form?: { revision: number; layout: FormLayoutSchema } | null;
  schema: EntityFormSchema;
  designer?: SurfaceDesigner;
}
export interface SurfaceDesigner {
  can_publish: boolean;
  can_create_field: boolean;
  publish_reason: string;
  create_field_reason: string;
  field_types: { id: SchemaField["kind"]; title: string }[];
  locked_fields: Record<string, string>;
  limits: { table_tabs: number; tab_title: number; field_title: number; options: number };
}
export const useSurface = (code: string, enabled = true) =>
  useEngineQuery<SurfaceSchema>("surface", `surfaces/${code}/`, Boolean(code && enabled));

type ReferenceLabels = Record<string, Record<string, Pick<SchemaOption, "title" | "color">>>;
type SurfaceData = { values: Record<string, FormValues>; labels?: ReferenceLabels };

export function useSurfaceValues(code: string, ids: string[], columns?: string[]) {
  const query = useSurfaceData(code, ids, columns);
  return { ...query, data: query.data?.values };
}

function useSurfaceData(code: string, ids: string[], columns?: string[], includeLabels = false) {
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
      const identifiers = key.split(","),
        batches: string[][] = [];
      for (let i = 0; i < identifiers.length; i += 100) batches.push(identifiers.slice(i, i + 100));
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
      const labels: ReferenceLabels = {};
      for (const response of responses)
        for (const [field, names] of Object.entries(response.labels || {}))
          labels[field] = { ...labels[field], ...names };
      return { values: Object.assign({}, ...responses.map((response) => response.values)), labels };
    },
  });
}

function textOf(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return textOf(node.props.children);
  return "";
}

function nativeField(node: ReactNode, fields: NativeField[]) {
  if (!isValidElement<Record<string, unknown>>(node)) return undefined;
  const props = node.props;
  const label =
    typeof props.label === "string"
      ? props.label
      : node.type === "label"
        ? textOf(
            Children.toArray(props.children as ReactNode).find(
              (child) => typeof child === "string" || (isValidElement(child) && child.type === "span")
            )
          ).trim()
        : "";
  return fields.find(
    (field) => props["data-surface-field"] === field.code || field.title === label || field.aliases.includes(label)
  );
}

export const surfaceFormColumns = (surface?: SurfaceSchema) =>
  surface?.form_columns ?? surface?.definition.form_columns ?? surface?.form?.layout.columns;

/** Apply settings and group adjacent fields while retaining their business controls and surrounding content. */
export function configureNativeFields(children: ReactNode, fields: NativeField[], columns?: 1 | 2 | 3): ReactNode {
  const controls = (node: ReactNode, field: NativeField): ReactNode =>
    Children.map(node, (child) => {
      if (!isValidElement<Record<string, unknown>>(child)) return child;
      const props = child.props;
      if (typeof child.type === "string" && ["input", "textarea", "select"].includes(child.type))
        return cloneElement(child, {
          required: props.type === "checkbox" ? undefined : field.required,
          ...(field.placeholder !== undefined ? { placeholder: field.placeholder } : {}),
        });
      return props.children ? cloneElement(child, { children: controls(props.children as ReactNode, field) }) : child;
    });
  const configured = Children.map(children, (child) => {
    if (!isValidElement<Record<string, unknown>>(child)) return child;
    const props = child.props;
    const label =
      typeof props.label === "string"
        ? props.label
        : child.type === "label"
          ? textOf(
              Children.toArray(props.children as ReactNode).find(
                (c) => typeof c === "string" || (isValidElement(c) && c.type === "span")
              )
            ).trim()
          : "";
    const field = nativeField(child, fields);
    if (field) {
      if (field.hidden) return null;
      if (typeof child.type === "string" && ["input", "textarea", "select"].includes(child.type))
        return (
          <label className="surface-native-control">
            <span>{field.title}</span>
            {cloneElement(child, {
              required: props.type === "checkbox" ? undefined : field.required,
              ...(field.placeholder !== undefined ? { placeholder: field.placeholder } : {}),
            })}
            {field.help_text && <small className="surface-field-help">{field.help_text}</small>}
          </label>
        );
      const fieldChildren = props["data-surface-field"]
        ? configureNativeFields(props.children as ReactNode, fields)
        : (props.children as ReactNode);
      const content = Children.map(controls(fieldChildren, field), (item) => {
        if (typeof item === "string" && item.trim() === label) return field.title;
        if (
          child.type === "label" &&
          isValidElement<{ children?: ReactNode }>(item) &&
          item.type === "span" &&
          textOf(item) === label
        )
          return cloneElement(item, { children: field.title });
        return item;
      });
      return cloneElement(child, {
        ...(typeof props.label === "string"
          ? { label: field.title, ...(field.help_text !== undefined ? { hint: field.help_text } : {}) }
          : {}),
        children:
          child.type === "label" && field.help_text ? (
            <>
              {content}
              <small className="surface-field-help">{field.help_text}</small>
            </>
          ) : (
            content
          ),
      });
    }
    return props.children
      ? cloneElement(child, { children: configureNativeFields(props.children as ReactNode, fields, columns) })
      : child;
  });
  if (!columns) return configured;
  const result: ReactNode[] = [];
  let group: { node: ReactElement; field: NativeField }[] = [];
  const flush = () => {
    if (!group.length) return;
    result.push(
      <div className="surface-form-layout" key={`fields-${group[0].node.key}`}>
        <div
          className="surface-layout-grid"
          data-columns={columns}
          style={{ "--surface-columns": columns } as CSSProperties}
        >
          {group.map(({ node, field }) => (
            <div
              className={`surface-layout-item${["long_text", "rich_text", "file"].includes(field.kind) ? " is-wide" : ""}`}
              key={node.key}
            >
              {node}
            </div>
          ))}
        </div>
      </div>
    );
    group = [];
  };
  for (const node of Children.toArray(configured)) {
    const field = nativeField(node, fields);
    if (field && isValidElement(node)) group.push({ node, field });
    else {
      flush();
      result.push(node);
    }
  }
  flush();
  return result;
}

export function ConfiguredFields({ code, children }: { code: string; children: ReactNode }) {
  const client = useContext(QueryClientContext);
  return client ? <ConnectedFields code={code}>{children}</ConnectedFields> : <>{children}</>;
}

function ConnectedFields({ code, children }: { code: string; children: ReactNode }) {
  const config = useSurface(code);
  return <>{configureNativeFields(children, config.data?.native_fields || [], surfaceFormColumns(config.data))}</>;
}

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

export function SurfaceForm({
  code,
  recordId = "",
  children,
  onSubmit,
  ...props
}: Omit<FormHTMLAttributes<HTMLFormElement>, "onSubmit"> & {
  code: string;
  recordId?: string;
  onSubmit: (event: FormEvent<HTMLFormElement>, values: FormValues) => void;
}) {
  const config = useSurface(code),
    stored = useSurfaceValues(code, recordId ? [recordId] : []);
  const transport = useSurfaceTransport(code, recordId);
  const [values, setValues] = useState<FormValues>({}),
    [ready, setReady] = useState(""),
    [errors, setErrors] = useState<Record<string, string>>({});
  const formKey = `${code}:${recordId || "new"}`;
  const setDirty = useUIStore((s) => s.setFormDirty);
  useEffect(() => {
    if (config.data && (!recordId || stored.data) && ready !== formKey) {
      setValues({ ...config.data.schema.defaults, ...stored.data?.[recordId] });
      setReady(formKey);
    }
  }, [config.data, stored.data, recordId, formKey, ready]);
  const baseline = { ...config.data?.schema.defaults, ...stored.data?.[recordId] };
  const dirty = ready === formKey && JSON.stringify(values) !== JSON.stringify(baseline);
  useEffect(() => {
    setDirty(`surface:${formKey}`, dirty);
    return () => setDirty(`surface:${formKey}`, false);
  }, [dirty, formKey, setDirty]);
  const failure = config.error || stored.error;
  const content = Children.toArray(children);
  const isAction = (node: ReactNode) =>
    isValidElement<{ type?: string }>(node) && (node.type === "footer" || node.props.type === "submit");
  // Render existing fields while loading; submitting waits for the server schema.
  return (
    <form
      {...props}
      onSubmit={(event) => {
        event.preventDefault();
        if (!config.data || ready !== formKey || failure) return;
        const validation = validateSchemaValues(config.data.schema, values);
        setErrors(validation);
        if (Object.keys(validation).length) return;
        const submitted = Object.fromEntries(
          config.data.schema.fields
            .filter((f) => f.kind !== "computed" && !f.config.readonly && f.is_active && fieldVisible(f, values))
            .map((f) => [f.code, values[f.code] ?? null])
        );
        onSubmit(event, submitted);
      }}
    >
      {configureNativeFields(
        content.filter((node) => !isAction(node)),
        config.data?.native_fields || [],
        surfaceFormColumns(config.data)
      )}
      <ErrorNotice message={failure && errorMessage(failure, "تنظیمات فرم دریافت نشد. دوباره تلاش کنید.")} />
      {!!config.data?.schema.fields.length && (
        <div className="surface-extra-fields">
          <SchemaDrivenForm
            schema={config.data.schema}
            values={values}
            onChange={setValues}
            errors={errors}
            disabled={ready !== formKey || Boolean(failure)}
            editing={Boolean(recordId)}
            {...transport}
          />
        </div>
      )}
      {ready !== formKey && !failure && <p role="status">در حال دریافت تنظیمات فرم…</p>}
      {content.filter(isAction)}
    </form>
  );
}

export function SurfaceFields({
  code,
  recordId,
  children,
  onChange,
  disabled = false,
}: {
  code: string;
  recordId: string;
  children?: ReactNode;
  onChange: (values: FormValues) => void;
  disabled?: boolean;
}) {
  const config = useSurface(code),
    stored = useSurfaceValues(code, recordId ? [recordId] : []),
    transport = useSurfaceTransport(code, recordId);
  const [values, setValues] = useState<FormValues>({}),
    [ready, setReady] = useState("");
  const formKey = `${code}:${recordId}`;
  useEffect(() => {
    if (config.data && stored.data && ready !== formKey) {
      setValues({ ...config.data.schema.defaults, ...stored.data[recordId] });
      setReady(formKey);
    }
  }, [config.data, stored.data, recordId, ready, formKey]);
  const setDirty = useUIStore((state) => state.setFormDirty);
  const dirty =
    ready === formKey &&
    JSON.stringify(values) !== JSON.stringify({ ...config.data?.schema.defaults, ...stored.data?.[recordId] });
  useEffect(() => {
    setDirty(`surface-fields:${formKey}`, dirty);
    return () => setDirty(`surface-fields:${formKey}`, false);
  }, [dirty, formKey, setDirty]);
  return (
    <>
      {configureNativeFields(children, config.data?.native_fields || [], surfaceFormColumns(config.data))}
      <ErrorNotice message={(config.error || stored.error) && "دریافت اطلاعات تکمیلی انجام نشد."} />
      {!!config.data?.schema.fields.length && (
        <div className="surface-extra-fields">
          <SchemaDrivenForm
            schema={config.data.schema}
            values={values}
            disabled={disabled || ready !== formKey}
            editing
            onChange={(next) => {
              setValues(next);
              if (config.data)
                onChange(
                  Object.fromEntries(
                    config.data.schema.fields
                      .filter(
                        (f) => f.kind !== "computed" && !f.config.readonly && f.is_active && fieldVisible(f, next)
                      )
                      .map((f) => [f.code, next[f.code] ?? null])
                  )
                );
            }}
            {...transport}
          />
        </div>
      )}
    </>
  );
}

type SurfaceFieldValueProps = {
  field: SchemaField & { options_surface?: string; options_subtype?: string };
  value: FormValues[string] | undefined;
  code: string;
  recordId: string;
  recordValues?: FormValues;
  labels?: ReferenceLabels[string];
  labelsLoading?: boolean;
};

export function SurfaceFieldValue(props: SurfaceFieldValueProps) {
  const reference = Boolean(
    props.field.lookup || ["select", "multi_select", "user", "unit", "role", "relation"].includes(props.field.kind)
  );
  return props.labels === undefined && reference ? (
    <QueriedSurfaceValue {...props} />
  ) : (
    <ResolvedSurfaceValue
      {...props}
      options={props.labels || {}}
      pending={props.labelsLoading === true}
      failed={false}
    />
  );
}

function QueriedSurfaceValue({ field, value, code, recordId, recordValues }: SurfaceFieldValueProps) {
  const transport = useSurfaceTransport(field.options_surface || code, recordId, Boolean(field.options_surface));
  const slug = useEngineSlug();
  const reference = Boolean(
    field.lookup || ["select", "multi_select", "user", "unit", "role", "relation"].includes(field.kind)
  );
  const ids = Array.isArray(value) ? value : value == null ? [] : [String(value)];
  const key = ids.join(",");
  const parent = field.config.depends_on ? String(recordValues?.[field.config.depends_on] || "") : undefined;
  const labelQuery = useQuery({
    queryKey: [
      "entity-engine",
      slug,
      "surface-labels",
      field.options_surface || code,
      field.options_subtype || "",
      field.code,
      parent,
      key,
    ],
    enabled: Boolean(slug && reference && key),
    queryFn: async () => {
      const response = await transport.loadOptions(field, "", 1, parent, key.split(","), true);
      return Object.fromEntries(response.results.map((option) => [option.id, option])) as Record<string, SchemaOption>;
    },
  });
  return (
    <ResolvedSurfaceValue
      field={field}
      value={value}
      code={code}
      recordId={recordId}
      options={labelQuery.data || {}}
      pending={labelQuery.isPending}
      failed={labelQuery.isError}
    />
  );
}

function ResolvedSurfaceValue({
  field,
  value,
  code,
  recordId,
  options,
  pending,
  failed,
}: SurfaceFieldValueProps & {
  options: ReferenceLabels[string];
  pending: boolean;
  failed: boolean;
}) {
  const transport = useSurfaceTransport(field.options_surface || code, recordId, Boolean(field.options_surface));
  const reference = Boolean(
    field.lookup || ["select", "multi_select", "user", "unit", "role", "relation"].includes(field.kind)
  );
  const ids = Array.isArray(value) ? value : value == null ? [] : [String(value)];
  if (value == null || value === "" || (Array.isArray(value) && !value.length)) return <>—</>;
  if (field.kind === "file")
    return (
      <>
        {ids.map((id, i) => (
          <a key={id} href={transport.fileHref(field, id)} target="_blank" rel="noreferrer">
            پیوست {(i + 1).toLocaleString("fa-IR")}{" "}
          </a>
        ))}
      </>
    );
  if (reference) {
    const items = ids.map((id) => ({
      id,
      label: plainText(
        options[id]?.title ||
          (pending ? "در حال دریافت نام…" : failed ? "نام دریافت نشد" : "مورد حذف‌شده یا خارج از دسترسی")
      ),
      color: /^#[\da-fA-F]{3}(?:[\da-fA-F]{3})?(?:[\da-fA-F]{2})?$/.test(options[id]?.color || "")
        ? options[id].color
        : undefined,
    }));
    if (!items.some((item) => item.color)) return <>{items.map((item) => item.label).join("، ")}</>;
    return (
      <span className="surface-reference-values">
        {items.map((item) => (
          <span key={item.id} className="surface-value-chip">
            {item.color && <i aria-hidden="true" style={{ backgroundColor: item.color }} />}
            {item.label}
          </span>
        ))}
      </span>
    );
  }
  if (field.kind === "date" || field.kind === "datetime")
    return (
      <>{persianDate(String(value), field.kind === "datetime" ? { hour: "2-digit", minute: "2-digit" } : undefined)}</>
    );
  if (typeof value === "boolean") return <>{value ? "بله" : "خیر"}</>;
  if (typeof value === "object" && !Array.isArray(value))
    return (
      <>
        {persianDate(value.start)} تا {persianDate(value.end)}
      </>
    );
  if (field.kind === "rich_text") return <>{plainText(value)}</>;
  return <>{Array.isArray(value) ? value.map(plainText).join("، ") : plainText(value)}</>;
}

const surfaceRowId = (row: ReactElement) =>
  String(row.key || "")
    .split("$")
    .at(-1) || "";

type SurfaceTableProps = {
  selection?: { ids: string[]; onChange: (ids: string[]) => void; disabled?: boolean };
  onExport?: (options: GridExportOptions) => Promise<void>;
  renderFieldCell?: (recordId: string, field: SchemaField) => ReactNode | undefined;
  code: string;
  dynamicColumns?: boolean;
  toolbar?: ReactNode;
  children: ReactNode;
} & React.TableHTMLAttributes<HTMLTableElement>;

export function visibleSurfaceColumns(available: string[], provided: string[], hidden: string[], dynamic: boolean) {
  const actions = "native:عملیات";
  const required = [
    "native:ایجادکنندهٔ تیکت",
    "native:تاریخ ایجاد تیکت",
    "native:مهلت انجام",
    "native:تاریخ پایان تیکت",
  ];
  const columns = available.filter(
    (column) => column !== actions && !hidden.includes(column) && (!dynamic || provided.includes(column))
  );
  for (const column of required) if (provided.includes(column) && !columns.includes(column)) columns.push(column);
  return provided.includes(actions) ? [...columns, actions] : columns;
}

export function workValueColumns(code: string, columns: string[], fields: SchemaField[]): string[] | undefined {
  const custom = columns.filter((column) => !column.startsWith("native:"));
  if (!["task", "ticket"].includes(code) || !custom.length || custom.some((column) => !column.startsWith("engine:")))
    return undefined;
  const required = new Set(custom.map((column) => column.slice("engine:".length)));
  for (const name of required) {
    const dependency = fields.find((field) => field.code === name)?.config.depends_on;
    if (typeof dependency === "string" && fields.some((field) => field.code === dependency)) required.add(dependency);
  }
  return Array.from(required);
}

export function SurfaceTable(props: SurfaceTableProps) {
  const client = useContext(QueryClientContext);
  if (client) return <ConnectedTable {...props} />;
  const {
    code: _code,
    dynamicColumns: _dynamicColumns,
    toolbar: _toolbar,
    onExport: _onExport,
    renderFieldCell: _renderFieldCell,
    selection: _selection,
    ...tableProps
  } = props;
  return <ScrollableTable {...tableProps} />;
}

function ConnectedTable({
  code,
  dynamicColumns = false,
  toolbar,
  children,
  onExport,
  renderFieldCell,
  selection,
  ...props
}: SurfaceTableProps) {
  const workTable = code === "ticket" || code === "task";
  const slug = useEngineSlug();
  const labelsLoading = useIsFetching({ queryKey: ["entity-engine", slug, "surface-labels"] }) > 0;
  const { data: currentUser } = useCurrentUser();
  const config = useSurface(code),
    { data: access } = useWorkspaceAccess();
  const engineCode = config.data?.engine || ({ users: "user", units: "unit" } as Record<string, string>)[code];
  const [summaryId, setSummaryId] = useState<string | null>(null);
  const elements = Children.toArray(children).filter(isValidElement) as ReactElement<{ children?: ReactNode }>[];
  const head = elements.find((element) => element.type === "thead"),
    body = elements.find((element) => element.type === "tbody");
  const headerRow = Children.toArray(head?.props.children).find(isValidElement) as
    | ReactElement<{ children?: ReactNode }>
    | undefined;
  const headings = Children.toArray(headerRow?.props.children);
  const rows = Children.toArray(body?.props.children).filter(isValidElement) as ReactElement<{
    children?: ReactNode;
  }>[];
  const [activeTab, setActiveTab] = useState("");
  const [ownTabs, setOwnTabs] = useLocalTabs(code);
  const [columnChoicesByTab, setColumnChoicesByTab] = useTabColumnChoices(code);
  const tabs = [...(config.data?.definition.table_tabs || []), ...ownTabs];
  const tabView = useVisibleTableTabs(
    code,
    tabs.map((tab) => tab.id)
  );
  const visibleTabs = workTable ? [] : tabs.filter((tab) => tabView.isVisible(tab.id));
  const mainVisible = workTable || tabView.isVisible(MAIN_TABLE_TAB);
  const currentTab = workTable
    ? ""
    : activeTab && tabView.isVisible(activeTab)
      ? activeTab
      : mainVisible
        ? ""
        : visibleTabs[0]?.id || "";
  const selectedTab = tabs.find((tab) => tab.id === currentTab);
  const providedColumns = headings.map((h) => canonicalSurfaceColumn(code, `native:${textOf(h) || "عملیات"}`));
  const configuredTitle = config.data?.schema.fields.find((field) => field.code === "title")?.title;
  const nativeColumnTitle = (column: string) =>
    column === "native:عنوان کار" && configuredTitle ? configuredTitle : column.slice("native:".length);
  const configuredColumns = canonicalSurfaceColumns(code, config.data?.definition.columns || providedColumns);
  const baseColumns = dynamicColumns
    ? [
        ...configuredColumns.filter((column) => providedColumns.includes(column)),
        ...providedColumns.filter((column) => !configuredColumns.includes(column)),
      ]
    : configuredColumns;
  const availableColumns = canonicalSurfaceColumns(code, selectedTab?.columns || baseColumns);
  const activeColumnKey = selectedTab?.id || MAIN_TABLE_TAB;
  const hiddenColumns = canonicalSurfaceColumns(
    code,
    workTable ? [] : columnChoicesByTab.find((item) => item.tabId === activeColumnKey)?.hidden || []
  );
  const columns = visibleSurfaceColumns(availableColumns, providedColumns, hiddenColumns, dynamicColumns);
  const fields: (SchemaField & { options_surface?: string })[] = config.data?.table_fields || [
    ...(config.data?.schema.fields || []),
    ...(config.data?.engine_fields || []),
  ];
  const tableData = useSurfaceData(
    code,
    columns.some((c) => !c.startsWith("native:")) ? rows.map(surfaceRowId) : [],
    workValueColumns(code, columns, fields),
    true
  );
  const values = { ...tableData, data: tableData.data?.values };
  const columnChoices = [
    ...new Set(
      [
        ...baseColumns,
        ...headings.map((h) => canonicalSurfaceColumn(code, `native:${textOf(h) || "عملیات"}`)),
        ...fields
          .filter((f) => f.is_active && !("options_surface" in f && f.options_surface))
          .map((f) => `field:${f.code}`),
        ...fields
          .filter((f) => f.is_active && "options_surface" in f && f.options_surface)
          .map((f) => `engine:${f.code}`),
      ].map((id) => canonicalSurfaceColumn(code, id))
    ),
  ].map((id) => ({
    id,
    title: id.startsWith("native:")
      ? nativeColumnTitle(id)
      : fields.find((f) => f.code === id.slice(id.indexOf(":") + 1))?.title || id,
  }));
  return (
    <div className="surface-table-wrap">
      {engineCode && summaryId && (
        <RecordSummaryDrawer
          code={engineCode}
          id={summaryId}
          viewId=""
          rows={rows.map((row) => ({ id: surfaceRowId(row) }))}
          onSelect={setSummaryId}
        />
      )}
      <ErrorNotice
        message={
          (config.error || values.error) &&
          errorMessage(config.error || values.error, "دریافت تنظیمات یا اطلاعات ستون‌ها انجام نشد.")
        }
      />
      {!workTable && (
        <div className="surface-table-toolbar">
          <div className="surface-table-tabs" role="tablist" aria-label="تب‌های جدول">
            {mainVisible && (
              <button type="button" role="tab" aria-selected={!selectedTab} onClick={() => setActiveTab("")}>
                جدول اصلی
              </button>
            )}
            {visibleTabs.map((tab) => (
              <button
                type="button"
                key={tab.id}
                role="tab"
                aria-selected={selectedTab?.id === tab.id}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.title}
              </button>
            ))}
          </div>
          <div className="surface-table-actions">
            {!workTable && (
              <TableTabPicker
                inline
                tabs={tabs}
                hidden={tabView.hidden}
                onChange={tabView.setHidden}
                activeTabTitle={selectedTab?.title || "جدول اصلی"}
                activeColumns={availableColumns
                  .filter((id) => id !== "native:عملیات")
                  .map((id) => ({
                    id,
                    title: columnChoices.find((choice) => choice.id === id)?.title || id,
                  }))}
                hiddenColumns={hiddenColumns}
                onHiddenColumnsChange={(hidden) =>
                  setColumnChoicesByTab([
                    ...columnChoicesByTab.filter((item) => item.tabId !== activeColumnKey),
                    { tabId: activeColumnKey, hidden },
                  ])
                }
                onDeleteTab={(id) => {
                  setOwnTabs(ownTabs.filter((tab) => tab.id !== id));
                  setColumnChoicesByTab(columnChoicesByTab.filter((item) => item.tabId !== id));
                  tabView.setHidden(tabView.hidden.filter((item) => item !== id));
                }}
              />
            )}
            {access?.can("FormDesigner.Publish") && (
              <Link
                className="surface-table-action is-icon"
                to={`/settings/engine?page=${code}&mode=columns`}
                title="تنظیم ستون‌ها و تب‌های این جدول برای همه"
                aria-label="تنظیم ستون‌ها و تب‌های این جدول برای همه"
              >
                <Settings2 size={15} aria-hidden="true" />
              </Link>
            )}
          </div>
        </div>
      )}
      {!columns.length && (
        <p className="surface-table-empty-columns">
          ستونی برای نمایش انتخاب نشده است؛ از «تب‌های من» ستون‌ها را دوباره فعال کنید.
        </p>
      )}
      <div style={props.style} aria-label={props["aria-label"]}>
        <MainTableGrid
          selection={selection}
          toolbar={toolbar}
          key={`${slug}:${currentUser?.id || "pending"}:${code}:${activeColumnKey}`}
          storageKey={`crm-main-grid:${slug}:${currentUser?.id || "pending"}:${code}:${activeColumnKey}`}
          tableClassName={props.className}
          allowExport={access?.can("Export.Data") === true}
          onExport={onExport}
          exportLoading={values.isFetching || labelsLoading}
          columns={columns.map((column) => ({
            field: column,
            title: columnChoices.find((choice) => choice.id === column)?.title || column.slice(column.indexOf(":") + 1),
            width: column === "native:عملیات" ? 100 : column.includes("عنوان") || column.includes("نام") ? 280 : 180,
          }))}
          rows={rows.map((element) => ({ id: surfaceRowId(element), element }))}
          rowClassName={(row) => (row.element.props as { className?: string }).className}
          cellClassName={(row, field) => {
            const cell = Children.toArray(row.element.props.children)[providedColumns.indexOf(field)];
            return isValidElement<{ className?: string }>(cell) ? cell.props.className : undefined;
          }}
          cellText={(row, column) => {
            if (!column.startsWith("native:")) {
              const name = column.slice(column.indexOf(":") + 1);
              const value = values.data?.[row.id]?.[name];
              const names = tableData.data?.labels?.[name];
              const items = Array.isArray(value) ? value : value == null ? [] : [value];
              return items.map((item) => plainText(names?.[String(item)]?.title ?? item)).join("، ");
            }
            const cell = Children.toArray(row.element.props.children)[providedColumns.indexOf(column)];
            const content = textOf(cell);
            if (content) return content;
            const child = isValidElement<{ children?: ReactNode }>(cell)
              ? Children.toArray(cell.props.children).find(isValidElement)
              : null;
            if (isValidElement<{ issue?: { statusLabel?: string; status?: string } }>(child))
              return child.props.issue?.statusLabel || child.props.issue?.status || "";
            return "";
          }}
          renderGroupLabel={(row, column) => {
            const name = column.slice(column.indexOf(":") + 1);
            const field = fields.find((item) => item.code === name);
            if (
              !column.startsWith("native:") &&
              field &&
              (field.lookup || ["select", "multi_select", "user", "unit", "role", "relation"].includes(field.kind))
            )
              return (
                <SurfaceFieldValue
                  code={code}
                  recordId={row.id}
                  field={field}
                  value={values.data?.[row.id]?.[name]}
                  recordValues={values.data?.[row.id]}
                  labels={tableData.data?.labels?.[name] || {}}
                  labelsLoading={tableData.isFetching}
                />
              );
            if (!column.startsWith("native:")) return plainText(values.data?.[row.id]?.[name]) || "بدون مقدار";
            const cell = Children.toArray(row.element.props.children)[providedColumns.indexOf(column)];
            const content = textOf(cell);
            if (content) return content;
            const child = isValidElement<{ children?: ReactNode }>(cell)
              ? Children.toArray(cell.props.children).find(isValidElement)
              : null;
            return isValidElement<{ issue?: { statusLabel?: string; status?: string } }>(child)
              ? child.props.issue?.statusLabel || child.props.issue?.status || "بدون مقدار"
              : "بدون مقدار";
          }}
          onRowClick={engineCode ? (row) => setSummaryId(row.id) : undefined}
          renderCell={(row, column) => {
            if (column.field.startsWith("native:")) {
              const index = providedColumns.indexOf(column.field);
              const cell = Children.toArray(row.element.props.children)[index];
              if (!isValidElement<{ children?: ReactNode; className?: string }>(cell)) return "—";
              return <div className={cell.props.className}>{cell.props.children}</div>;
            }
            const name = column.field.slice(column.field.indexOf(":") + 1);
            const field = fields.find((item) => item.code === name);
            const customCell = field ? renderFieldCell?.(row.id, field) : undefined;
            if (customCell !== undefined) return customCell;
            return field ? (
              <AutoScrollText>
                <SurfaceFieldValue
                  code={code}
                  recordId={row.id}
                  field={field}
                  value={values.data?.[row.id]?.[name]}
                  recordValues={values.data?.[row.id]}
                  labels={tableData.data?.labels?.[name] || {}}
                  labelsLoading={tableData.isFetching}
                />
              </AutoScrollText>
            ) : (
              "—"
            );
          }}
        />
      </div>
    </div>
  );
}
