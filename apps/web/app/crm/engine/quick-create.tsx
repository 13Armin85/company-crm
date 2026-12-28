import { useState } from "react";
import { useCrmLocation as useLocation } from "../navigation";
import { AccessModal } from "../access/components";
import { Skeleton } from "../components";
import { useUIStore } from "../store";
import { useEngineCatalog } from "./api";
import { EngineRecordForm } from "./record-form";
import { ticketTypeOptions } from "../ticket-types";

export default function QuickCreate() {
  const location = useLocation(),
    kind = useUIStore((state) => state.createKind),
    close = useUIStore((state) => state.setCreateOpen);
  const catalog = useEngineCatalog();
  const [selectedSubtype, setSubtype] = useState<string | null>(null);
  const projectId = location.pathname.match(/^\/projects\/([^/]+)/)?.[1];
  const code = kind === "project" ? "project" : "ticket";
  const ticketTypes = ticketTypeOptions(catalog.data?.entities ?? []).filter((type) => type.can_create !== false);
  const preferred = ticketTypes.find((type) => type.ticket_type_default)?.code ?? "";
  const subtype =
    selectedSubtype === null
      ? preferred
      : ticketTypes.some((type) => type.code === selectedSubtype)
        ? selectedSubtype
        : "";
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
