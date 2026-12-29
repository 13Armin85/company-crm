import { visibleFormLayout } from "./form-layout";
import { changedCreationScope, creationFormValues } from "./form-defaults";
import { DurationInput } from "../ticket/duration-input";
import { durationError } from "../ticket/duration";
import { reconcileReadonlyFields, recordChanges, mergeRecordChanges } from "./record-sync";
import { isAxiosError } from "axios";
import { ErrorNotice, ErrorState } from "../error-state";
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { Check } from "lucide-react";
import { SchemaDrivenForm, fieldVisible } from "@plane/ui";
import type { EntityFormSchema, FormValues, OptionsLoader, SchemaField, SchemaOption } from "@plane/ui";
import type { TFileHandler } from "@plane/editor";
import { api, errorMessage } from "../api";
import { useUIStore } from "../store";
import { Button, Skeleton } from "../components";
import {
  useEngineCatalog,
  useEngineSchema,
  useEngineRecord,
  useEngineSlug,
  enginePath,
  useEngineMutation,
  fieldErrors,
} from "./api";
import { AccessModal } from "../access/components";
import { RelationFieldExtras, alignEntries, linkFieldsOf, missingLinkData, selectedIds } from "./relation-link-data";
import type { LinkEntry } from "./relation-link-data";
import type { EngineRecord } from "./api";
import { entityDisplaySchema } from "./presentation";
import { DuplicateFeedback, duplicateDetails } from "./duplicate-feedback";
import { validateRecordEdit } from "./record-validation";

const noEmbeddedUpload = async (): Promise<string> => {
  throw new Error("برای فایل از فیلد آپلود فرم استفاده کنید.");
};
const RichTextEditorWithRef = lazy(async () => ({ default: (await import("@plane/editor")).RichTextEditorWithRef }));
const fileHandler: TFileHandler = {
  assetsUploadStatus: {},
  cancel: () => {},
  checkIfAssetExists: async () => false,
  delete: async () => {},
  getAssetDownloadSrc: async () => "",
  getAssetSrc: async () => "",
  restore: async () => {},
  upload: noEmbeddedUpload,
  duplicate: noEmbeddedUpload,
  validation: { maxFileSize: 5242880 },
};

export function EngineRichText({
  field,
  value,
  onChange,
  disabled,
  hideColorPicker = false,
}: {
  field: SchemaField;
  value: string;
  onChange: (value: string) => void;
  disabled: boolean;
  hideColorPicker?: boolean;
}) {
  return (
    <div className="engine-rich-text">
      <Suspense fallback={<span>در حال آماده‌سازی ویرایشگر…</span>}>
        <RichTextEditorWithRef
          hideColorPicker={hideColorPicker}
          id={`engine-rich-${field.code}`}
          initialValue={value || "<p></p>"}
          value={value || "<p></p>"}
          editable={!disabled}
          disabledExtensions={["image", "issue-embed", "slash-commands"]}
          flaggedExtensions={[]}
          fileHandler={fileHandler}
          mentionHandler={{ renderComponent: () => null }}
          extendedEditorProps={{}}
          getEditorMetaData={() => ({ file_assets: [], user_mentions: [] })}
          onChange={(_json, html) => onChange(html)}
          placeholder={field.placeholder || "متن را بنویسید…"}
        />
      </Suspense>
    </div>
  );
}

export function RelationPreview({ code, id }: { code: string; id: string }) {
  const { data, error, isLoading } = useEngineRecord(code, id);
  if (isLoading) return <span>در حال دریافت…</span>;
  if (error) return <span>اطلاعات مرتبط در دسترس نیست.</span>;
  return (
    <div className="engine-preview">
      <strong>{data?.title}</strong>
      <small>{data?.number}</small>
      {["task", "ticket", "project", "leave"].includes(code) && (
        <Link
          to={`/edit/${code}/${id}`}
          target={["ticket", "task"].includes(code) ? "_blank" : undefined}
          rel="noopener noreferrer"
        >
          باز کردن جزئیات
        </Link>
      )}
    </div>
  );
}

export function useSchemaTransport(code: string, subtype = "", library = false, record = "", surface?: "table") {
  const slug = useEngineSlug();
  const loadOptions = useCallback<OptionsLoader>(
    async (field, search, page, parent, selected, resolve) => {
      const params = new URLSearchParams({
        search,
        page: String(page),
        page_size: "30",
        ...(parent ? { parent } : {}),
        ...(subtype ? { subtype } : {}),
        ...(selected?.length ? { selected: selected.join(",") } : {}),
        ...(resolve ? { resolve: "true" } : {}),
        ...(library ? { library: "true" } : {}),
        ...(record ? { record } : {}),
        ...(surface ? { surface } : {}),
        // A self relation never offers the record being edited.
        ...(record && field.config.self_relation ? { exclude: record } : {}),
      });
      return (await api.get(`${enginePath(slug)}/entities/${code}/options/${field.code}/?${params}`)).data;
    },
    [code, slug, subtype, library, record, surface]
  );
  const uploadFile = useCallback(
    async (field: SchemaField, file: File): Promise<SchemaOption> => {
      const data = new FormData();
      data.append("file", file);
      if (subtype) data.append("subtype", subtype);
      return (await api.post(`${enginePath(slug)}/entities/${code}/files/${field.code}/`, data)).data;
    },
    [code, slug, subtype]
  );
  const fileHref = useCallback(
    (field: SchemaField, id: string) =>
      `${enginePath(slug)}/entities/${code}/files/${field.code}/${id}/?${new URLSearchParams({ ...(record ? { record } : {}), ...(subtype ? { subtype } : {}) })}`,
    [code, slug, record, subtype]
  );
  return {
    loadOptions,
    uploadFile,
    fileHref,
    relationHref: (field: SchemaField, id: string) =>
      ["task", "ticket", "project", "leave"].includes(field.relation_entity || "")
        ? `/edit/${field.relation_entity}/${id}`
        : "#",
    renderRelationPreview: (field: SchemaField, id: string) => (
      <RelationPreview code={field.relation_entity || ""} id={id} />
    ),
    renderRichText: (field: SchemaField, value: string, onChange: (value: string) => void, disabled: boolean) => (
      <EngineRichText
        field={field}
        value={value}
        onChange={onChange}
        disabled={disabled}
        hideColorPicker={["ticket", "task"].includes(code)}
      />
    ),
  };
}

export function EngineRecordForm({
  code,
  id = "",
  subtype = "",
  initialValues,
  onSaved,
  onCancel,
  readOnly = false,
  onDirtyChange,
  visibleFields,
  optionsRevision,
}: {
  code: string;
  id?: string;
  subtype?: string;
  initialValues?: FormValues;
  onSaved?: (record: EngineRecord) => void;
  onCancel?: () => void;
  readOnly?: boolean;
  onDirtyChange?: (dirty: boolean) => void;
  visibleFields?: string[];
  optionsRevision?: string;
}) {
  const schemaQuery = useEngineSchema(code, subtype, id),
    recordQuery = useEngineRecord(code, id);
  const phoneTicket = ["ticket-phone", "phone-call"].includes(recordQuery.data?.subtype || subtype || "");
  const [durationDays, setDurationDays] = useState("0");
  const [durationHours, setDurationHours] = useState("0");
  const mutation = useEngineMutation(),
    transport = useSchemaTransport(code, recordQuery.data?.subtype || subtype, false, id);
  const [values, setValues] = useState<FormValues>({}),
    [errors, setErrors] = useState<Record<string, string>>({}),
    [readyKey, setReadyKey] = useState("");
  // Values and revision the form was loaded from: an external change (e.g. a workflow step)
  // reloads an untouched form instead of making it look edited.
  const [baseline, setBaseline] = useState<{
    values: FormValues;
    revision?: number;
    relations: Record<string, LinkEntry[]>;
  }>({ values: {}, relations: {} });
  const [showServerVersion, setShowServerVersion] = useState(false);
  const [savedWithWarning, setSavedWithWarning] = useState<EngineRecord | null>(null);
  const [links, setLinks] = useState<Record<string, LinkEntry[]>>({});
  const [quickCreate, setQuickCreate] = useState<SchemaField | null>(null);
  const catalog = useEngineCatalog();
  const setDirty = useUIStore((s) => s.setFormDirty);
  const schema = schemaQuery.data,
    record = recordQuery.data;
  const key = `${code}:${subtype}:${id}`;
  const dirty =
    readyKey === key &&
    (JSON.stringify(values) !== JSON.stringify(baseline.values) ||
      JSON.stringify(links) !== JSON.stringify(baseline.relations) ||
      (code === "ticket" && !id && (Number(durationDays) !== 0 || Number(durationHours) !== 0)));
  const serverChanged = Boolean(id && dirty && record && record.revision !== baseline.revision);
  useEffect(() => {
    if (!schema || (id && !record)) return;
    const loaded = record ? { ...schema.defaults, ...record.values } : creationFormValues(schema, initialValues);
    const changedOutside =
      readyKey === key &&
      !dirty &&
      (record?.revision !== baseline.revision || JSON.stringify(loaded) !== JSON.stringify(baseline.values));
    if (readyKey === key && !changedOutside) {
      if (record && dirty) {
        const synchronized = reconcileReadonlyFields(schema, values, baseline.values, loaded);
        if (synchronized.values !== values) setValues(synchronized.values);
        if (synchronized.baseline !== baseline.values)
          setBaseline((old) => ({ ...old, values: synchronized.baseline }));
      }
      return;
    }
    setValues(loaded);
    setBaseline({ values: loaded, revision: record?.revision, relations: record?.relation_data || {} });
    setShowServerVersion(false);
    setLinks(record?.relation_data || {});
    setReadyKey(key);
    setErrors({});
  }, [schema, record, id, initialValues, key, readyKey, baseline.revision, baseline.values, values, dirty]);
  useEffect(() => {
    onDirtyChange?.(dirty && !readOnly);
    setDirty(`entity:${key}`, dirty && !readOnly);
    return () => setDirty(`entity:${key}`, false);
  }, [dirty, key, readOnly, setDirty, onDirtyChange]);
  const canEdit = !readOnly && (!id || Boolean(record?.can_edit));
  const relationFields = (schema?.fields || []).filter(
    (field) =>
      field.kind === "relation" &&
      field.is_active &&
      !field.config.readonly &&
      Boolean(field.config.relation_id) &&
      (!visibleFields || visibleFields.includes(field.code)) &&
      fieldVisible(field, values, schema!)
  );
  const canCreate = (entity?: string | null) =>
    Boolean(catalog.data?.entities.find((item) => item.code === entity && !item.parent)?.can_create);
  const linkEntries = (field: SchemaField) => alignEntries(selectedIds(values[field.code]), links[field.code]);
  const failure = schemaQuery.error || recordQuery.error || mutation.error;
  if (schemaQuery.isLoading || (id && recordQuery.isLoading) || (readyKey !== key && !failure))
    return <Skeleton rows={4} />;
  if (
    [schemaQuery.error, recordQuery.error].some(
      (error) => isAxiosError(error) && [401, 403, 404].includes(error.response?.status || 0)
    )
  )
    return (
      <ErrorState
        message={errorMessage(schemaQuery.error || recordQuery.error, "دسترسی به این رکورد دیگر برقرار نیست.")}
      />
    );
  if (!schema)
    return <ErrorState message={errorMessage(failure, "فرم منتشرشده دریافت نشد. دوباره صفحه را بارگذاری کنید.")} />;
  function relationData() {
    const entries = Object.fromEntries(
      relationFields
        .filter(
          (field) =>
            linkFieldsOf(field).length &&
            (!id || JSON.stringify(linkEntries(field)) !== JSON.stringify(baseline.relations[field.code] || []))
        )
        .map((field) => [field.code, linkEntries(field)])
    );
    return Object.keys(entries).length ? entries : null;
  }
  return (
    <>
      <form
        className="engine-record-form"
        onSubmit={async (event) => {
          event.preventDefault();
          if (!canEdit || mutation.isPending || serverChanged) return;
          const invalid = validateRecordEdit(schema, values, id ? baseline.values : undefined);
          if (code === "ticket" && !id && !phoneTicket) {
            const durationMessage = durationError(durationDays, durationHours, true);
            if (durationMessage) invalid.target_duration = durationMessage;
            const production =
              (schema as EntityFormSchema & { production_recipients?: string[] }).production_recipients || [];
            const recipient = schema.fields.find(
              (field) =>
                ["assignee_ids", "assignee_id"].includes(field.binding.source || "") || field.code === "assignee"
            );
            const selected = recipient ? values[recipient.code] : null;
            if (
              (Array.isArray(selected) ? selected : [selected]).some((user) => production.includes(String(user))) &&
              Number(durationDays) * 24 + Number(durationHours) === 0
            ) {
              invalid.target_duration = "برای اعضای واحدهای توسعه و تولید، تعیین مهلت انجام الزامی است.";
            }
          }
          for (const field of relationFields) {
            if (id && JSON.stringify(linkEntries(field)) === JSON.stringify(baseline.relations[field.code] || []))
              continue;
            const message = missingLinkData(linkFieldsOf(field), linkEntries(field));
            if (message && !invalid[field.code]) invalid[field.code] = message;
          }
          setErrors(invalid);
          if (Object.keys(invalid).length) return;
          const localChanges = id ? recordChanges(values, baseline.values) : values;
          const payload = Object.fromEntries(
            schema.fields
              .filter(
                (f) =>
                  f.is_active &&
                  (!["ticket", "task"].includes(code) ||
                    !["start_date", "target_date"].includes(f.binding.source || "")) &&
                  fieldVisible(f, values, schema) &&
                  f.kind !== "computed" &&
                  !f.config.readonly &&
                  Object.hasOwn(localChanges, f.code) &&
                  localChanges[f.code] !== undefined
              )
              .map((f) => [f.code, localChanges[f.code]])
          );
          try {
            const result = (await mutation.mutateAsync({
              path: `entities/${code}/records/${id ? `${id}/` : ""}`,
              method: id ? "patch" : "post",
              data: {
                values: payload,
                ...(code === "ticket" && !id && !phoneTicket
                  ? { target_duration: { days: Number(durationDays), hours: Number(durationHours) } }
                  : {}),
                ...(relationData() ? { relation_data: relationData() } : {}),
                ...(id ? { revision: baseline.revision } : {}),
                ...(subtype ? { subtype } : {}),
              },
            })) as EngineRecord;
            setDirty(`entity:${key}`, false);
            setReadyKey("");
            if (result.warnings?.length) setSavedWithWarning(result);
            else onSaved?.(result);
          } catch (error) {
            setErrors(fieldErrors(error));
            if (isAxiosError(error) && error.response?.status === 409) await recordQuery.refetch();
          }
        }}
      >
        <ErrorNotice
          message={failure && errorMessage(failure, "ذخیره انجام نشد؛ مقادیر و دسترسی خود را بررسی کنید.")}
        />
        {serverChanged && record && (
          <section className="engine-preview" aria-label="تعارض نسخهٔ رکورد">
            <p role="alert">
              این رکورد در سرور تغییر کرده است. تغییرات شما حفظ شده‌اند؛ پیش از ذخیره، نسخهٔ جدید را بررسی و ادغام کنید.
            </p>
            <Button variant="secondary" onClick={() => setShowServerVersion(!showServerVersion)}>
              {showServerVersion ? "بستن نسخهٔ سرور" : "مشاهدهٔ نسخهٔ جدید سرور"}
            </Button>
            {showServerVersion && (
              <SchemaDrivenForm
                schema={entityDisplaySchema(schema)}
                values={{ ...schema.defaults, ...record.values }}
                onChange={() => {}}
                disabled
                {...transport}
              />
            )}
            <Button
              variant="secondary"
              disabled={mutation.isPending || !canEdit}
              onClick={() => {
                const incoming = { ...schema.defaults, ...record.values };
                const editedLinks = Object.fromEntries(
                  relationFields
                    .filter(
                      (field) =>
                        JSON.stringify(linkEntries(field)) !== JSON.stringify(baseline.relations[field.code] || [])
                    )
                    .map((field) => [field.code, linkEntries(field)])
                );
                setValues(mergeRecordChanges(values, baseline.values, incoming));
                setLinks({ ...record.relation_data, ...editedLinks });
                setBaseline({ values: incoming, revision: record.revision, relations: record.relation_data || {} });
                setErrors({});
                setShowServerVersion(false);
                mutation.reset();
              }}
            >
              ادغام تغییرات من با نسخهٔ جدید
            </Button>
          </section>
        )}
        <DuplicateFeedback details={duplicateDetails(mutation.error)} />
        {savedWithWarning && (
          <>
            <p role="status">رکورد با هشدار ثبت شد.</p>
            <DuplicateFeedback details={savedWithWarning.warnings || []} />
            <Button
              onClick={() => {
                onSaved?.(savedWithWarning);
                setSavedWithWarning(null);
              }}
            >
              ادامه
            </Button>
          </>
        )}
        <SchemaDrivenForm
          key={optionsRevision}
          schema={entityDisplaySchema(
            visibleFields
              ? {
                  ...schema,
                  layout: visibleFormLayout(
                    schema.layout,
                    visibleFields.filter(
                      (field) =>
                        !["ticket", "task"].includes(code) ||
                        !schema.fields.some(
                          (item) =>
                            item.code === field && ["start_date", "target_date"].includes(item.binding.source || "")
                        )
                    )
                  ),
                }
              : ["ticket", "task"].includes(code)
                ? {
                    ...schema,
                    layout: visibleFormLayout(
                      schema.layout,
                      schema.fields
                        .filter((field) => !["start_date", "target_date"].includes(field.binding.source || ""))
                        .map((field) => field.code)
                    ),
                  }
                : schema
          )}
          values={values}
          onChange={(next) => {
            setValues(id ? next : changedCreationScope(schema, values, next));
          }}
          errors={errors}
          disabled={!canEdit || mutation.isPending}
          editing={Boolean(id)}
          {...transport}
          renderFieldAddon={(field) =>
            canEdit && relationFields.some((item) => item.code === field.code) ? (
              <RelationFieldExtras
                field={field}
                entries={linkEntries(field)}
                canCreate={canCreate(field.relation_entity)}
                disabled={mutation.isPending}
                onChange={(entries) => setLinks({ ...links, [field.code]: entries })}
                onCreate={() => setQuickCreate(field)}
              />
            ) : null
          }
        />
        {code === "ticket" && !id && !phoneTicket && (
          <DurationInput
            days={durationDays}
            hours={durationHours}
            onDays={setDurationDays}
            onHours={setDurationHours}
          />
        )}
        {errors.target_duration && (
          <p role="alert" className="ticket-error-text">
            {errors.target_duration}
          </p>
        )}
        <footer className="engine-form-footer">
          {canEdit && (
            <Button type="submit" disabled={mutation.isPending || Boolean(savedWithWarning) || serverChanged}>
              {mutation.isPending ? (
                "در حال ذخیره…"
              ) : (
                <>
                  <Check size={16} strokeWidth={2.4} aria-hidden="true" />
                  {id ? "ذخیره تغییرات" : "ثبت"}
                </>
              )}
            </Button>
          )}
          {onCancel && (
            <Button type="button" variant="secondary" onClick={onCancel} disabled={mutation.isPending}>
              بستن
            </Button>
          )}
        </footer>
      </form>
      {quickCreate?.relation_entity && (
        // Rendered outside the outer form so the nested form's submit cannot bubble into it.
        <AccessModal title={`ساخت ${quickCreate.title}`} onClose={() => setQuickCreate(null)}>
          <EngineRecordForm
            code={quickCreate.relation_entity}
            onSaved={(created) => {
              const field = quickCreate;
              setValues((current) => ({
                ...current,
                [field.code]: field.config.multiple ? [...selectedIds(current[field.code]), created.id] : created.id,
              }));
              setQuickCreate(null);
            }}
            onCancel={() => setQuickCreate(null)}
          />
        </AccessModal>
      )}
    </>
  );
}
