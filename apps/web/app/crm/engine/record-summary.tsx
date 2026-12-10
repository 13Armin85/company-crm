import type { FieldValue } from "@plane/ui";
import type { CSSProperties } from "react";
import { useEngineQuery } from "./api";
import { ViewValue } from "./view-value";
import type { ViewField, ViewResult } from "./view-types";
import { entityDisplayTitle } from "./presentation";

export function EntityRecordSummary({
  code,
  id,
  excludeFields,
}: {
  code: string;
  id: string;
  excludeFields?: ReadonlySet<string>;
}) {
  const result = useEngineQuery<{
    fields: (ViewField & { field: string; value: FieldValue })[];
    labels: ViewResult["labels"];
    columns?: number;
  }>("summary", `entities/${code}/records/${id}/summary/`, Boolean(id && id !== "new"));
  const fields = result.data?.fields.filter(
    ({ field, field_code }) => !excludeFields?.has(field) && (field.includes(".") || !excludeFields?.has(field_code))
  );
  if (!fields?.length) return null;
  return (
    <section
      className="engine-record-summary engine-record-summary-grid"
      aria-label="خلاصه اطلاعات"
      style={{ "--summary-columns": result.data?.columns || 2 } as CSSProperties}
    >
      <h2 className="engine-record-summary-title">
        {excludeFields ? "اطلاعات تکمیلی" : code === "ticket" ? "خلاصه تیکت" : "خلاصه اطلاعات"}
      </h2>
      {fields.map((field) => (
        <div key={field.field}>
          <small>{entityDisplayTitle(field.title)}</small>
          <ViewValue field={field} value={field.value} labels={result.data!.labels[field.field]} />
        </div>
      ))}
    </section>
  );
}
