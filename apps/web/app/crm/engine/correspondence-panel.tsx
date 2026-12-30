import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../api";
import { Button } from "../components";
import { ErrorNotice } from "../error-state";
import { useEngineSlug } from "./api";

interface CorrespondenceState {
  record_id: string;
  type?: {
    description?: string;
    group?: string;
    extensions?: string[];
    max_mb?: number;
    max_count?: number;
    version?: number;
  };
  files?: { id: string; name: string; size: number }[];
  can_attach?: boolean;
  attachment_required?: boolean;
  requires_signature?: boolean;
  template_problem?: string;
  template_number?: number;
  step_title?: string;
  requester?: string;
  type_title?: string;
  step_type?: string;
  summary?: Record<string, string>;
  approvals?: { code: string; title: string; signer?: { name: string; job: string; signed_at: string } }[];
  completed?: boolean;
  revision: number;
  is_requester: boolean;
  can_resubmit: boolean;
  form_version: string | null;
  start_transitions: { code: string; label: string; kind: string; blocked: boolean }[];
  workflow: {
    id: string;
    revision: number;
    step: string;
    transitions: { code: string; label: string; kind: string; blocked: boolean }[];
  } | null;
  signatures: {
    id: string;
    action: string;
    actor: string;
    at: string;
    signed?: boolean;
    step?: string;
    document?: { id: string; number: number };
    revision: number;
  }[];
}

export function CorrespondencePanel({ code, recordId, title }: { code: string; recordId: string; title: string }) {
  const slug = useEngineSlug();
  const queryClient = useQueryClient();
  const base = `/api/workspaces/${slug}/correspondence/${code}/records/${recordId}/`;
  const state = useQuery({
    queryKey: ["correspondence", slug, code, recordId],
    enabled: Boolean(slug && code && recordId),
    queryFn: async ({ signal }): Promise<CorrespondenceState> => (await api.get(base, { signal })).data,
  });
  const files = useMutation({
    mutationFn: async (value: File | string) => {
      if (typeof value === "string") return api.delete(base + "files/" + value + "/");
      const body = new FormData();
      body.set("file", value);
      return api.post(base + "files/", body);
    },
    onSuccess: () => state.refetch(),
  });
  const [reason, setReason] = useState("");
  const sign = useMutation({
    mutationFn: async ({ action, transition }: { action: "send" | "approve" | "decision"; transition?: string }) =>
      action === "decision"
        ? api.post(`/api/workspaces/${slug}/workflows/runs/${state.data?.workflow?.id}/transition/`, {
            revision: state.data?.workflow?.revision,
            transition,
            reason,
          })
        : api.post(`${base}${action}/`, {
            revision: state.data?.revision,
            workflow_revision: state.data?.workflow?.revision,
            transition,
          }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["correspondence", slug, code, recordId] }),
        queryClient.invalidateQueries({ queryKey: ["correspondence-list", slug] }),
        queryClient.invalidateQueries({ queryKey: ["workflow-inbox", slug] }),
        queryClient.invalidateQueries({ queryKey: ["workflow-record", slug, code, recordId] }),
        queryClient.invalidateQueries({ queryKey: ["entity-engine", slug] }),
      ]);
    },
  });
  if (state.isLoading) return <p className="workflow-muted">اطلاعات امضا در حال دریافت است…</p>;
  if (state.error || !state.data)
    return <ErrorNotice message={errorMessage(state.error, "دریافت وضعیت امضای این درخواست انجام نشد.")} />;

  const current = state.data;
  const signedChoices =
    current.workflow?.transitions.filter(
      (item) => !item.blocked && ["approve", "advance", "end"].includes(item.kind)
    ) ?? [];
  const action = current.is_requester && (!current.workflow || current.can_resubmit) ? "send" : "approve";
  const choices = current.completed
    ? []
    : current.workflow
      ? signedChoices
      : current.is_requester
        ? current.start_transitions.length
          ? current.start_transitions
          : [{ code: "", label: "ارسال", kind: "advance", blocked: false }]
        : [];
  const submit = (transition?: string) => {
    if (
      current.requires_signature !== false &&
      !window.confirm(`خلاصهٔ درخواست «${title}» را بررسی کرده‌اید و امضای خود را برای همین نسخه ثبت می‌کنید؟`)
    )
      return;
    sign.mutate({ action, transition });
  };
  const signature = current.requires_signature !== false;
  const config = current.type;
  const receipts = current.signatures.filter((item) => item.document);
  return (
    <section className="workflow-panel correspondence-panel" dir="rtl" aria-label="امضا و ارسال مکاتبه">
      <h2>{current.step_title || "بررسی نهایی و امضا"}</h2>
      {current.requester && (
        <p>
          {current.type_title} · درخواست‌کننده {current.requester}
        </p>
      )}
      {current.summary && (
        <dl>
          {Object.entries(current.summary).map(([field, value]) => (
            <div key={field}>
              <dt>{field}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {config?.version && (
        <p>
          نسخهٔ نوع {config.version.toLocaleString("fa-IR")} ·{" "}
          {current.template_number ? "نسخهٔ قالب " + current.template_number.toLocaleString("fa-IR") : "پیش‌نمایش HTML"}
        </p>
      )}
      {current.template_problem && choices.length > 0 && <p role="status">{current.template_problem}</p>}
      {config?.extensions && (
        <section aria-label="پیوست‌های درخواست">
          <h3>{current.attachment_required ? "پیوست الزامی" : "پیوست‌ها"}</h3>
          {current.can_attach && (
            <label
              className="letter-drop"
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => {
                event.preventDefault();
                for (const file of event.dataTransfer.files) files.mutate(file);
              }}
            >
              فایل را رها کنید یا برای انتخاب بزنید · {config.extensions.join("، ")} · حداکثر {config.max_count} فایل،
              هرکدام {config.max_mb} مگابایت
              <input
                multiple
                type="file"
                accept={config.extensions.map((ext) => "." + ext).join(",")}
                onChange={(event) => {
                  for (const file of Array.from(event.target.files || [])) files.mutate(file);
                  event.target.value = "";
                }}
              />
            </label>
          )}
          {files.isPending && <progress aria-label="بارگذاری پیوست" />}
          {files.error && <ErrorNotice message={errorMessage(files.error, "ثبت پیوست انجام نشد.")} />}
          {current.files?.map((file) => (
            <div key={file.id}>
              <a href={base + "files/" + file.id + "/"}>
                {file.name} · {Math.ceil(file.size / 1024).toLocaleString("fa-IR")} کیلوبایت
              </a>
              {current.can_attach && (
                <button
                  type="button"
                  className="button"
                  disabled={files.isPending}
                  onClick={() => files.mutate(file.id)}
                >
                  حذف پیوست
                </button>
              )}
            </div>
          ))}
        </section>
      )}
      {current.approvals?.length ? (
        <section aria-label="جایگاه امضاها">
          <h3>امضاهای فرم</h3>
          <dl>
            {current.approvals.map((stage) => (
              <div key={stage.code}>
                <dt>{stage.title}</dt>
                <dd>
                  {stage.signer
                    ? [stage.signer.name, stage.signer.job, stage.signer.signed_at].filter(Boolean).join(" · ")
                    : "در انتظار امضا"}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}
      {signature && choices.length > 0 && (
        <p>اطلاعات ثبت‌شده در خلاصهٔ همین صفحه نمایش داده می‌شود. امضای شما فقط به نسخهٔ فعلی این درخواست پیوند می‌خورد.</p>
      )}
      <a className="correspondence-print" href={`${base}print/`} target="_blank" rel="noopener noreferrer">
        چاپ درخواست
      </a>
      {!current.form_version && <p role="alert">فرم این نوع درخواست هنوز منتشر نشده است.</p>}
      {choices.length > 0 && current.form_version && (
        <div className="workflow-actions">
          {choices.map((choice) => (
            <Button
              key={choice.code}
              disabled={
                sign.isPending ||
                files.isPending ||
                Boolean(signature && current.template_problem) ||
                Boolean(current.attachment_required && !current.files?.length)
              }
              onClick={() => submit(choice.code || undefined)}
            >
              {!signature
                ? choice.label
                : action === "approve" && current.step_type === "approval"
                  ? "تأیید و امضا"
                  : action === "send"
                    ? current.workflow
                      ? "امضا و ارسال مجدد"
                      : "امضا و ارسال"
                    : "امضا و تأیید"}
              {signature && choices.length > 1 ? `: ${choice.label}` : ""}
            </Button>
          ))}
        </div>
      )}
      {current.workflow?.transitions.some((edge) => ["reject", "return"].includes(edge.kind)) && (
        <fieldset>
          <legend>رد یا بازگشت برای اصلاح</legend>
          <label>
            دلیل تصمیم
            <textarea maxLength={2000} value={reason} onChange={(event) => setReason(event.target.value)} />
          </label>
          {current.workflow.transitions
            .filter((edge) => ["reject", "return"].includes(edge.kind))
            .map((edge) => (
              <Button
                key={edge.code}
                variant="secondary"
                disabled={sign.isPending || !reason.trim() || edge.blocked}
                onClick={() => sign.mutate({ action: "decision", transition: edge.code })}
              >
                {edge.label}
              </Button>
            ))}
        </fieldset>
      )}
      {sign.error && <ErrorNotice message={errorMessage(sign.error, "ثبت امضا و اقدام انجام نشد.")} />}
      {receipts.length > 0 && <a href={base + "files/?word=1"}>دریافت آخرین نسخهٔ Word</a>}
      {current.signatures.length > 0 && (
        <div>
          <h3>سابقهٔ امضا</h3>
          <ol>
            {current.signatures.map((item) => (
              <li key={item.id}>
                {item.step} · {item.actor} · {item.action === "send" ? "ارسال" : "تأیید"} ·{" "}
                {new Date(item.at).toLocaleString("fa-IR")}
                {item.signed === false ? " · بدون امضا" : ""}
                {item.document && (
                  <a href={base + "files/" + item.document.id + "/?word=1"}>
                    {" "}
                    · سند این مرحله، قالب {item.document.number}
                  </a>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
