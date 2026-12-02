import type { FieldValue } from "@plane/ui";
import type { CSSProperties } from "react";
import { useEngineQuery } from "./api";
import { ViewValue } from "./view-value";
import type { ViewField, ViewResult } from "./view-types";
import { entityDisplayTitle } from "./presentation";

export function EntityRecordSummary({ code, id }: { code: string; id: string }) {
  const result = useEngineQuery<{
    fields: (ViewField & { field: string; value: FieldValue })[];
    labels: ViewResult["labels"];
    columns?: number;
  }>("summary", `entities/${code}/records/${id}/summary/`, Boolean(id && id !== "new"));
  if (!result.data?.fields.length) return null;
  return (
    <section
      className="engine-record-summary engine-record-summary-grid"
      aria-label="خلاصه اطلاعات"
      style={{ "--summary-columns": result.data.columns || 2 } as CSSProperties}
    >
      <h2 className="engine-record-summary-title">{code === "ticket" ? "خلاصه تیکت" : "خلاصه اطلاعات"}</h2>
      {result.data.fields.map((field) => (
        <div key={field.field}>
          <small>{entityDisplayTitle(field.title)}</small>
          <ViewValue field={field} value={field.value} labels={result.data!.labels[field.field]} />
        </div>
      ))}
    </section>
  );
}
