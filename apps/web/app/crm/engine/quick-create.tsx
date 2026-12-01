import { useState } from "react";
import { useCrmLocation as useLocation } from "../navigation";
import { AccessModal } from "../access/components";
import { Skeleton } from "../components";
import { useUIStore } from "../store";
import { useEngineCatalog } from "./api";
import { EngineRecordForm } from "./record-form";

export default function QuickCreate() {
  const location = useLocation(),
    kind = useUIStore((state) => state.createKind),
    close = useUIStore((state) => state.setCreateOpen);
  const catalog = useEngineCatalog();
  const [subtype, setSubtype] = useState("");
  const projectId = location.pathname.match(/^\/projects\/([^/]+)/)?.[1];
  const code = kind === "project" ? "project" : "ticket";
  const ticket = catalog.data?.entities.find((entity) => entity.code === "ticket" && !entity.parent);
  const ticketTypes = (
    catalog.data?.entities.filter((entity) => entity.parent === ticket?.id && entity.is_active) ?? []
  )
    .slice()
    // oxlint-disable-next-line unicorn/no-array-sort -- Keep compatibility with the ES2022 browser target.
    .sort(
      (left, right) =>
        (left.ticket_type_order ?? Number.MAX_SAFE_INTEGER) - (right.ticket_type_order ?? Number.MAX_SAFE_INTEGER) ||
        left.title.localeCompare(right.title, "fa")
    );
  return (
    <AccessModal title={kind === "project" ? "پروژه جدید" : "تیکت جدید"} onClose={() => close(false)}>
      {code === "ticket" && catalog.isLoading ? <Skeleton rows={2} /> : null}
      {code === "ticket" && catalog.error ? <p role="alert">فهرست نوع‌های تیکت دریافت نشد.</p> : null}
      {code === "ticket" && ticketTypes.length > 0 ? (
        <label className="engine-subtype">
          <span>نوع تیکت</span>
          <select value={subtype} onChange={(event) => setSubtype(event.target.value)} required>
            <option value="">نوع تیکت را انتخاب کنید</option>
            {ticketTypes.map((type) => (
              <option key={type.id} value={type.code}>
                {type.title}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {(code === "project" || (catalog.data && !catalog.error && (!ticketTypes.length || subtype))) && (
        <EngineRecordForm
          key={`${code}:${subtype}`}
          code={code}
          subtype={subtype}
          initialValues={code === "ticket" && projectId ? { project: projectId } : undefined}
          onSaved={() => close(false)}
          onCancel={() => close(false)}
        />
      )}
    </AccessModal>
  );
}
