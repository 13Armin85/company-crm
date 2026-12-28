import { useEffect, useState } from "react";
import { BellRing } from "lucide-react";
import { AccessModal } from "../access/components";
import { Button, Skeleton } from "../components/primitives";
import { ErrorNotice } from "../error-state";
import { errorMessage, useWorkspaceAccess } from "../api";
import { useTicketActionCenter } from "../api/ticket-actions";
import type { OverdueTicket } from "../api/ticket-actions";
import { useTicketExtensionReview, useDecideTicketExtension } from "../api/ticket";
import { persianDate } from "../utils";
import { ExtensionDialog } from "./ticket-panel";
import { DurationInput } from "./duration-input";
import { durationError, durationParts } from "./duration";
import "../../../styles/deadline-actions.css";

export const overdueAlarmKey = (row: { id: string; target_at: string | null }) => `${row.id}:${row.target_at}`;

export function OverdueTicketInfo({ ticket }: { ticket: Pick<OverdueTicket, "number" | "title"> }) {
  return (
    <dl className="overdue-ticket-info">
      <div>
        <dt>شماره تیکت</dt>
        <dd dir="auto">{ticket.number}</dd>
      </div>
      <div>
        <dt>موضوع تیکت</dt>
        <dd>{ticket.title}</dd>
      </div>
    </dl>
  );
}

export function OverdueTicketAlarm() {
  const { data: access } = useWorkspaceAccess();
  const center = useTicketActionCenter(access?.can("Issue.View") === true);
  const [dismissed, setDismissed] = useState<string[]>([]);
  const [opened, setOpened] = useState<OverdueTicket>();
  useEffect(() => {
    const next = center.data?.overdue.find((row) => !dismissed.includes(overdueAlarmKey(row)));
    if (opened || !next || document.querySelector('[role="dialog"]')) return;
    setOpened(next);
  }, [center.data, dismissed, opened]);
  useEffect(() => {
    // Audio policies may require a prior user gesture; the visual alert always works.
    if (!opened || typeof AudioContext === "undefined") return;
    const context = new AudioContext();
    const closeAudio = () => {
      if (context.state !== "closed") void context.close().catch(() => {});
    };
    void context
      .resume()
      .then(() => {
        if (context.state !== "running") return undefined;
        const tone = context.createOscillator(),
          gain = context.createGain();
        gain.gain.value = 0.06;
        tone.frequency.value = 660;
        tone.connect(gain);
        gain.connect(context.destination);
        tone.start();
        tone.stop(context.currentTime + 0.25);
        tone.addEventListener("ended", closeAudio, { once: true });
        return undefined;
      })
      .catch(closeAudio);
    return closeAudio;
  }, [opened]);
  if (!opened) return null;
  const close = () => {
    setDismissed((rows) => [...rows, overdueAlarmKey(opened)]);
    setOpened(undefined);
    void center.refetch();
  };
  return (
    <AccessModal title="مهلت تیکت گذشته است" onClose={close}>
      <div className="overdue-ticket-alert" role="alert">
        <BellRing size={23} />
        <div>
          <OverdueTicketInfo ticket={opened} />
          <p>دلیل تأخیر و مدت تمدید را برای بررسی‌کنندگان تعیین‌شده در تنظیمات دسترسی ارسال کنید.</p>
        </div>
      </div>
      <ExtensionDialog key={opened.id} id={opened.id} onClose={close} bare />
    </AccessModal>
  );
}

export function ExtensionNotification({
  id,
  extensionId,
  onClose,
}: {
  id: string;
  extensionId: string;
  onClose: () => void;
}) {
  const card = useTicketExtensionReview(extensionId);
  const decision = useDecideTicketExtension(id);
  const row = card.data?.extension;
  const [duration, setDuration] = useState<{ days: string; hours: string }>();
  const [reason, setReason] = useState("");
  const [invalid, setInvalid] = useState("");
  const initial = durationParts(row?.minutes || 0);
  const parts = duration || { days: String(initial.days), hours: String(initial.hours) };
  const canDecide = row?.status === "pending" && card.data?.can_decide;
  const decided = row && row.status !== "pending";
  return (
    <AccessModal
      title={decided ? "نتیجهٔ درخواست تمدید تیکت" : "درخواست تمدید تیکت"}
      busy={decision.isPending}
      onClose={onClose}
    >
      {card.isLoading ? (
        <Skeleton rows={3} />
      ) : card.error ? (
        <ErrorNotice message={errorMessage(card.error, "درخواست دریافت نشد.")} />
      ) : !row ? (
        <p>این درخواست در دسترس نیست.</p>
      ) : (
        <form
          className="extension-review"
          onSubmit={(event) => {
            event.preventDefault();
            const error = durationError(parts.days, parts.hours);
            if (error) {
              setInvalid(error);
              return;
            }
            decision.mutate({
              extensionId,
              approve: true,
              reason,
              ...(duration
                ? { duration: { days: Number(parts.days), hours: Number(parts.hours) } }
                : { minutes: row.minutes ?? undefined }),
            });
          }}
        >
          {card.data && <OverdueTicketInfo ticket={card.data} />}
          <dl>
            <dt>درخواست‌کننده</dt>
            <dd>{row.requested_by}</dd>
            <dt>دلیل تأخیر</dt>
            <dd className="extension-full-reason">{row.reason}</dd>
            <dt>{decided ? "مهلت هنگام ثبت درخواست" : "مهلت فعلی"}</dt>
            <dd>{row.previous_target_text}</dd>
            <dt>{row.status === "approved" ? "موعد ثبت‌شده برای تمدید" : "پایان پیشنهادی"}</dt>
            <dd>{row.requested_target_text}</dd>
            <dt>وضعیت درخواست</dt>
            <dd>{row.status_title}</dd>
            {decided && row.decision_reason && (
              <>
                <dt>توضیح تصمیم</dt>
                <dd className="extension-full-reason">{row.decision_reason}</dd>
              </>
            )}
          </dl>
          {canDecide ? (
            <>
              <p>مدت افزوده‌شده به مهلت فعلی را مشخص کنید.</p>
              <DurationInput
                legend="مدت تمدید تأییدشده"
                days={parts.days}
                hours={parts.hours}
                onDays={(days) => setDuration({ ...parts, days })}
                onHours={(hours) => setDuration({ ...parts, hours })}
              />
              <label>
                توضیح تصمیم
                <textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={2000} />
              </label>
              <ErrorNotice message={invalid || (decision.error && errorMessage(decision.error, "تصمیم ثبت نشد."))} />
              <footer>
                <Button type="submit" disabled={decision.isPending}>
                  تأیید و افزایش مهلت
                </Button>
                <Button
                  variant="danger"
                  disabled={decision.isPending}
                  onClick={() => {
                    if (!reason.trim()) {
                      setInvalid("برای رد درخواست دلیل بنویسید.");
                      return;
                    }
                    decision.mutate({ extensionId, approve: false, reason });
                  }}
                >
                  رد درخواست
                </Button>
              </footer>
            </>
          ) : (
            <p role="status">
              {row.decided_at
                ? `بررسی شده توسط ${row.decided_by} · ${persianDate(row.decided_at, { year: "numeric", hour: "2-digit", minute: "2-digit" })}`
                : "این درخواست برای بررسی شما فعال نیست."}
            </p>
          )}
          {decision.isSuccess && <p role="status">تصمیم ثبت شد.</p>}
        </form>
      )}
      <footer>
        <Button variant="secondary" disabled={decision.isPending} onClick={onClose}>
          بستن
        </Button>
      </footer>
    </AccessModal>
  );
}
