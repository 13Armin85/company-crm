import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { AlignStartHorizontal } from "lucide-react";
import type { ReactNode } from "react";
import { AccessModal } from "../access/components";
import { api } from "../api";
import { persianDate, plainText } from "../utils";
import { TicketCorePanel } from "../ticket/ticket-panel";
import type { TicketMenuAction } from "../ticket/ticket-header";
import { WorkflowPanel } from "../workflow/panel";
import { enginePath, useEngineQuery, useEngineSchema, useEngineSlug } from "./api";
import type { EnginePage, EngineRecord } from "./api";
import { CorrespondencePanel } from "./correspondence-panel";
import { EngineRecordForm } from "./record-form";
import { EntityRecordSummary } from "./record-summary";
import { TaskNotes } from "./task-notes";

const descriptionSources = ["description_html", "description", "description_stripped"];
const overviewSources = new Set([
  ...descriptionSources,
  "name",
  "assignee_id",
  "assignee_ids",
  "created_by_id",
  "created_by",
  "created_at",
  "updated_at",
  "state_id",
  "work_status",
  "status",
  "priority",
  "project_id",
  "type_id",
  "target_date",
  "start_date",
  "target_at",
  "target_minutes",
  "number",
  "sequence_id",
  "work_number",
]);
const overviewFields = [
  "title",
  "rich_description",
  "description",
  "assignee",
  "ticket_assignees",
  "project",
  "ticket_type",
  "ticket_state",
  "task_status",
  "due_date",
  "priority",
  "creator",
  "customer",
  "customers",
];

function IncomingLinks({ id }: { id: string }) {
  const query = useEngineQuery<{ results: EnginePage["results"] }>(
    "relations",
    `entities/ticket/records/${id}/relations/`
  );
  if (query.error) return <p role="alert">دریافت ارتباط‌های ورودی انجام نشد.</p>;
  if (!query.data?.results.length) return null;
  return (
    <section className="ticket-history" aria-label="ارتباط‌های ورودی">
      <h3>ارتباط‌های ورودی</h3>
      <ul className="ticket-list">
        {query.data.results.map((row) => (
          <li key={`${row.entity}:${row.id}`}>
            <Link to={`/entities/${row.entity}/${row.id}`}>{row.title}</Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function TicketRecordWorkspace({
  record,
  actions,
  correspondence,
}: {
  record: EngineRecord;
  actions: TicketMenuAction[];
  correspondence?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [dirty, setDirty] = useState(false);
  const id = record.id;
  const slug = useEngineSlug();
  const schema = useEngineSchema("ticket", "", id);
  const fields = schema.data?.fields ?? [];
  const assignee = fields.find(
    (field) => field.kind === "user" && ["assignee_ids", "assignee_id"].includes(field.binding.source || "")
  );
  const assigneeValue = assignee ? record.values[assignee.code] : undefined;
  const assignees = (Array.isArray(assigneeValue) ? assigneeValue : [assigneeValue]).filter(
    (value): value is string => typeof value === "string" && Boolean(value)
  );
  const people = useQuery({
    queryKey: ["entity-engine", slug, "ticket-heading-assignees", id, assignee?.code, assignees],
    enabled: Boolean(slug && assignee && assignees.length),
    queryFn: async ({ signal }) =>
      (
        await api.get<{ results: { id: string; title: string }[] }>(
          `${enginePath(slug)}/entities/ticket/options/${assignee!.code}/`,
          { signal, params: { record: id, selected: assignees.join(","), resolve: "true", page_size: 100 } }
        )
      ).data.results,
  });
  const omitted = new Set([
    ...overviewFields,
    ...fields.filter((field) => overviewSources.has(field.binding.source || "")).map((field) => field.code),
  ]);
  const description = descriptionSources
    .map((source) => fields.find((field) => field.binding.source === source)?.code)
    .concat(["rich_description", "description"])
    .map((code) => plainText(code ? record.values[code] : ""))
    .find(Boolean);
  const closeEditor = () => {
    if (dirty && !window.confirm("تغییرات ذخیره‌نشده کنار گذاشته شوند؟")) return;
    setDirty(false);
    setEditing(false);
  };
  const facts: [string, ReactNode][] = [];
  if (assignee && !assignees.length) facts.push(["مسئول", "بدون مسئول"]);
  if (people.data?.length) facts.push(["مسئول", people.data.map((person) => person.title).join("، ")]);
  if (!record.is_active) facts.push(["فعالیت رکورد", "غیرفعال"]);
  if (record.created_at)
    facts.push([
      "ایجاد",
      <time key="created" dateTime={record.created_at}>
        {persianDate(record.created_at, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
      </time>,
    ]);
  if (record.updated_at && record.updated_at !== record.created_at)
    facts.push([
      "آخرین تغییر",
      <time key="updated" dateTime={record.updated_at}>
        {persianDate(record.updated_at, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
      </time>,
    ]);
  return (
    <>
      <TicketCorePanel
        id={id}
        page={{
          title: record.title,
          number: record.number,
          facts,
          actions,
          onEdit: record.can_edit ? () => setEditing(true) : undefined,
          overview: (
            <section className="ticket-overview" aria-label="اطلاعات تیکت">
              <h2>
                <AlignStartHorizontal size={17} aria-hidden="true" /> شرح درخواست
              </h2>
              <p className={description ? "ticket-description-text" : "ticket-muted"}>
                {description || "شرحی ثبت نشده است."}
              </p>
              <EntityRecordSummary code="ticket" id={id} excludeFields={omitted} />
            </section>
          ),
          workflow: (
            <>
              {correspondence && <CorrespondencePanel code="ticket" recordId={id} title={record.title} />}
              <WorkflowPanel code="ticket" id={id} signedTransitions={correspondence} />
            </>
          ),
          notes: <TaskNotes id={id} />,
          inverseRelations: <IncomingLinks id={id} />,
        }}
      />
      {editing && record.can_edit && (
        <AccessModal title="ویرایش تیکت" onClose={closeEditor}>
          <EngineRecordForm
            code="ticket"
            id={id}
            onDirtyChange={setDirty}
            onCancel={closeEditor}
            onSaved={() => {
              setDirty(false);
              setEditing(false);
            }}
          />
        </AccessModal>
      )}
    </>
  );
}
