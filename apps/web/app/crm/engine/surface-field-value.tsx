import { useQuery } from "@tanstack/react-query";
import type { FormValues, SchemaField, SchemaOption } from "@plane/ui";
import { useEngineSlug } from "./api";
import { useSurfaceTransport } from "./surface-transport";
import { identifierBatches, surfaceValueText } from "./table-values";
import type { ReferenceLabels } from "./table-values";
import { plainText } from "../utils";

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
      const responses = await Promise.all(
        identifierBatches(key.split(",")).map((batch) => transport.loadOptions(field, "", 1, parent, batch, true))
      );
      return Object.fromEntries(
        responses.flatMap((response) => response.results.map((option) => [option.id, option]))
      ) as Record<string, SchemaOption>;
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
  return <>{surfaceValueText(field, value)}</>;
}
