import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../api";
import { Button } from "../components";
import { ErrorNotice } from "../error-state";
import { useEngineSlug } from "./api";

interface CorrespondenceState {
  record_id: string;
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
  signatures: { id: string; action: string; actor: string; at: string; revision: number }[];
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
  const sign = useMutation({
    mutationFn: async ({ action, transition }: { action: "send" | "approve"; transition?: string }) =>
      api.post(`${base}${action}/`, {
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
  const choices = current.workflow
    ? signedChoices
    : current.is_requester
      ? current.start_transitions.length
        ? current.start_transitions
        : [{ code: "", label: "ارسال", kind: "advance", blocked: false }]
      : [];
  const submit = (transition?: string) => {
    if (!window.confirm(`خلاصهٔ درخواست «${title}» را بررسی کرده‌اید و امضای خود را برای همین نسخه ثبت می‌کنید؟`)) return;
    sign.mutate({ action, transition });
  };
  return (
    <section className="workflow-panel correspondence-panel" dir="rtl" aria-label="امضا و ارسال مکاتبه">
      <h2>بررسی نهایی و امضا</h2>
      <p>اطلاعات ثبت‌شده در خلاصهٔ همین صفحه نمایش داده می‌شود. امضای شما فقط به نسخهٔ فعلی این درخواست پیوند می‌خورد.</p>
      <a className="correspondence-print" href={`${base}print/`} target="_blank" rel="noopener noreferrer">
        چاپ درخواست
      </a>
      {!current.form_version && <p role="alert">فرم این نوع درخواست هنوز منتشر نشده است.</p>}
      {choices.length > 0 && current.form_version && (
        <div className="workflow-actions">
          {choices.map((choice) => (
            <Button key={choice.code} disabled={sign.isPending} onClick={() => submit(choice.code || undefined)}>
              {action === "send" ? (current.workflow ? "امضا و ارسال مجدد" : "امضا و ارسال") : "امضا و تأیید"}
              {choices.length > 1 ? `: ${choice.label}` : ""}
            </Button>
          ))}
        </div>
      )}
      {sign.error && <ErrorNotice message={errorMessage(sign.error, "ثبت امضا و اقدام انجام نشد.")} />}
      {current.signatures.length > 0 && (
        <div>
          <h3>سابقهٔ امضا</h3>
          <ol>
            {current.signatures.map((item) => (
              <li key={item.id}>
                {item.actor} · {item.action === "send" ? "ارسال" : "تأیید"} ·{" "}
                {new Date(item.at).toLocaleString("fa-IR")}
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
