import type { ReactNode } from "react";

export type FieldValue = string | number | boolean | null | string[] | { start: string; end: string };
export type FormValues = Record<string, FieldValue>;
export type FieldKind =
  | "short_text"
  | "long_text"
  | "rich_text"
  | "integer"
  | "decimal"
  | "money"
  | "percent"
  | "date"
  | "time"
  | "datetime"
  | "date_range"
  | "checkbox"
  | "boolean"
  | "select"
  | "multi_select"
  | "tags"
  | "user"
  | "unit"
  | "role"
  | "file"
  | "url"
  | "email"
  | "phone"
  | "rating"
  | "computed"
  | "relation";
export type Condition =
  | { op: "and" | "or"; rules: Condition[] }
  | {
      field: string;
      op:
        | "eq"
        | "ne"
        | "in"
        | "not_in"
        | "empty"
        | "not_empty"
        | "contains"
        | "not_contains"
        | "gt"
        | "gte"
        | "lt"
        | "lte"
        | "starts_with"
        | "between"
        | "contains_any"
        | "contains_all";
      value?: FieldValue | { dynamic: "today" | "actor" | "assignee" } | { dynamic: "field"; field: string };
    };
export type Formula =
  | { field: string }
  | { value: number | string }
  | { dynamic: "today" }
  | { op: "add" | "subtract" | "multiply" | "divide" | "date_diff"; args: [Formula, Formula] };
export interface FieldConfig {
  auto_number?: unknown;
  /** Evaluated creation default per parent scope; empty key means no parent. */
  scope_defaults?: Record<string, FieldValue>;
  condition_aliases?: Record<string, string>;
  /** Relation fields: the EntityRelation they belong to and its per-link field definitions. */
  relation_id?: string;
  relation_side?: "left" | "right";
  self_relation?: boolean;
  link_fields?: {
    code: string;
    title: string;
    kind: "integer" | "decimal" | "short_text" | "select";
    lookup?: string | null;
    config: { required?: boolean; min?: number; max?: number };
  }[];
  secret?: boolean;
  required?: boolean;
  hidden?: boolean;
  readonly?: boolean;
  editable_after_create?: boolean;
  default?:
    | FieldValue
    | { dynamic: "today" | "now" | "current_user" | "profile_name" | "profile_unit" | "profile_role" };
  default_dynamic?: "today" | "now" | "current_user" | "profile_name" | "profile_unit" | "profile_role" | "";
  required_if?: Condition | null;
  visible_if?: Condition | null;
  effective_visible?: boolean;
  min?: number;
  max?: number;
  min_length?: number;
  max_length?: number;
  regex?: string;
  regex_message?: string;
  unique?: boolean;
  unit?: string;
  stars?: number;
  multiple?: boolean;
  depends_on?: string;
  parent_required?: boolean;
  empty_message?: string;
  extensions?: string[];
  max_file_size?: number;
  formula?: Formula;
  lookup_codes?: boolean;
  provider?: string;
}
export interface FieldBinding {
  field: string;
  title?: string;
  source?: string;
  required?: boolean;
  hidden?: boolean;
  readonly?: boolean;
  editable_after_create?: boolean;
  default?:
    | FieldValue
    | { dynamic: "today" | "now" | "current_user" | "profile_name" | "profile_unit" | "profile_role" };
  required_if?: Condition | null;
  visible_if?: Condition | null;
  view_roles?: string[] | null;
  edit_roles?: string[] | null;
  stage?: string;
}
export interface SchemaField {
  id: string;
  code: string;
  title: string;
  kind: FieldKind;
  config: FieldConfig;
  help_text?: string;
  placeholder?: string;
  lookup?: string | null;
  relation_entity?: string | null;
  binding: FieldBinding;
  is_active: boolean;
  used?: boolean;
  show_in_summary?: boolean;
  searchable?: boolean;
  filterable?: boolean;
  table_visible?: boolean;
}
export interface FormSection {
  id: string;
  title?: string;
  tab?: string;
  columns: 1 | 2 | 3;
  bindings: FieldBinding[];
}
export interface FormLayoutSchema {
  independent?: boolean;
  columns?: 1 | 2 | 3;
  tabs: { id: string; title: string }[];
  sections: FormSection[];
}
export interface EntityFormSchema {
  time_zone?: string;
  entity: string;
  title: string;
  subtype?: string | null;
  schema_version: number;
  layout: FormLayoutSchema;
  fields: SchemaField[];
  defaults?: FormValues;
}
export interface SchemaOption {
  id: string;
  title: string;
  color?: string;
  disabled?: boolean;
}
export type OptionsLoader = (
  field: SchemaField,
  search: string,
  page: number,
  parent?: string,
  selected?: string[],
  resolve?: boolean
) => Promise<{ results: SchemaOption[]; count: number }>;
export interface SchemaFormProps {
  schema: EntityFormSchema;
  values: FormValues;
  onChange: (values: FormValues) => void;
  errors?: Record<string, string>;
  disabled?: boolean;
  editing?: boolean;
  loadOptions?: OptionsLoader;
  uploadFile?: (field: SchemaField, file: File) => Promise<SchemaOption>;
  fileHref?: (field: SchemaField, id: string) => string;
  relationHref?: (field: SchemaField, id: string) => string;
  renderRelationPreview?: (field: SchemaField, id: string) => ReactNode;
  /** Extra controls rendered under a field, e.g. relation link data or quick create. */
  renderFieldAddon?: (field: SchemaField) => ReactNode;
  renderRichText?: (
    field: SchemaField,
    value: string,
    onChange: (value: string) => void,
    disabled: boolean
  ) => ReactNode;
}
