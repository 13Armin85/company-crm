import { useId, useMemo, useRef, useState } from "react";
import { DialogTitle } from "@headlessui/react";
import { CalendarCheck, Plus, Trash2 } from "lucide-react";
import { ModalCore, PersianDatePicker, SearchableSelect } from "@plane/ui";
import { errorMessage } from "../api";
import { useSaveWorkCompletion, useTicketCompletion, useWorkCompletionPreview } from "../api/ticket";
import type { TicketCompletion, WorkPeriodInput } from "../api/ticket";
import { Button, Skeleton } from "../components";
import { useDebouncedValue } from "../table-query";
import { formatWorkingMinutes } from "../workflow/model";
import { faDigits, persianMoment } from "./model";
import { persianDate } from "../utils";

const reasons: Record<string, string> = {
  off_schedule: "بیرون از ساعت کاری",
  break: "استراحت",
  holiday: "تعطیلی",
  absence: "مرخصی تأییدشده",
  event: "بازهٔ رزروشدهٔ تقویم کاری",
};

export function WorkCompletionMenuItem({ id, select }: { id: string; select: (correct: boolean) => void }) {
  const { data, isLoading } = useTicketCompletion(id);
  return (
    <>
      <button
        type="button"
        className="issue-action-item"
        role="menuitem"
        disabled={!data?.can_record}
        onClick={() => select(false)}
      >
        <CalendarCheck size={15} aria-hidden="true" />
        ثبت انجام کار
        {!data?.can_record && <small>{isLoading ? "در حال بررسی…" : data?.why || "دسترسی دریافت نشد."}</small>}
      </button>
      {data?.can_correct && (
        <button type="button" className="issue-action-item" role="menuitem" onClick={() => select(true)}>
          اصلاح ردیف‌های انجام کار
        </button>
      )}
    </>
  );
}

export function WorkCompletionDialog({ id, correct, onClose }: { id: string; correct: boolean; onClose: () => void }) {
  const query = useTicketCompletion(id);
  return (
    <ModalCore
      isOpen
      className="create-modal ticket-modal ticket-work-modal"
      dialogClassName="ticket-dialog-layer"
      handleClose={onClose}
    >
      {query.data ? (
        <CompletionForm id={id} context={query.data} correct={correct} onClose={onClose} />
      ) : (
        <section className="ticket-dialog" dir="rtl">
          <DialogTitle as="h2">ثبت انجام کار</DialogTitle>
          {query.isLoading ? (
            <Skeleton rows={3} />
          ) : (
            <p role="alert">{errorMessage(query.error, "اطلاعات تیکت دریافت نشد.")}</p>
          )}
          <Button variant="secondary" onClick={onClose}>
            بستن
          </Button>
        </section>
      )}
    </ModalCore>
  );
}

function CompletionForm({
  id,
  context,
  correct,
  onClose,
}: {
  id: string;
  context: TicketCompletion;
  correct: boolean;
  onClose: () => void;
}) {
  const prefix = useId();
  const blank = (date: string): WorkPeriodInput => ({
    date,
    from: "",
    to: "",
    note: "",
    performer_id: context.default_performer,
  });
  const [rows, setRows] = useState(() =>
    (correct && context.work ? context.work.rows : [blank(context.today)]).map((row, key) => ({ key, row }))
  );
  const next = useRef(rows.length);
  const [note, setNote] = useState(correct ? (context.work?.note ?? "") : "");
  const [lateReason, setLateReason] = useState(correct ? (context.work?.late_reason ?? "") : "");
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [revision] = useState(context.revision);
  const draft = useMemo(() => rows.map(({ row }) => row), [rows]);
  const debounced = useDebouncedValue(draft, 200);
  const permitted = correct ? context.can_correct : context.can_record;
  const filled = draft.length > 0 && draft.every((row) => row.date && row.from && row.to);
  const canPreview = draft.some((row) => row.date && row.from && row.to);
  const settled = JSON.stringify(draft) === JSON.stringify(debounced);
  const preview = useWorkCompletionPreview(id, debounced, correct, permitted && canPreview && settled);
  const save = useSaveWorkCompletion(id);
  const result = permitted && canPreview && settled ? preview.data : undefined;
  const valid = Boolean(filled && result && result.seconds > 0 && !Object.keys(result.errors).length);
  const canSubmit = valid && (!result?.late || Boolean(lateReason.trim())) && (!correct || Boolean(reason.trim()));
  const update = (key: number, patch: Partial<WorkPeriodInput>) =>
    setRows((current) =>
      current.map((item) => (item.key === key ? { ...item, row: { ...item.row, ...patch } } : item))
    );
  const title = correct ? "اصلاح ردیف‌های انجام کار" : "ثبت انجام کار";
  return (
    <form
      className="ticket-dialog ticket-work-form"
      dir="rtl"
      onSubmit={(event) => {
        event.preventDefault();
        if (!canSubmit || save.isPending) return;
        void save
          .mutateAsync({
            action: correct ? "correct" : "record",
            revision,
            rows: draft,
            note,
            late_reason: lateReason,
            reason,
          })
          .then(({ work }) => {
            if (work.workflow_message) return setMessage(work.workflow_message);
            return onClose();
          })
          .catch(() => undefined);
      }}
    >
      <header>
        <DialogTitle as="h2">{title}</DialogTitle>
      </header>
      {message ? (
        <>
          <p role="status">{message}</p>
          <Button type="button" onClick={onClose}>
            بستن
          </Button>
        </>
      ) : !permitted ? (
        <>
          <p role="alert">{context.why}</p>
          <Button type="button" onClick={onClose}>
            بستن
          </Button>
        </>
      ) : (
        <>
          {rows.map(({ key, row }, index) => {
            const calculated = result?.rows.find((item) => item.index === index);
            return (
              <fieldset key={key} className="ticket-work-period">
                <legend>ردیف {faDigits(index + 1)}</legend>
                <div className="ticket-work-period-grid">
                  <PersianDatePicker
                    id={`${prefix}-date-${key}`}
                    label="تاریخ انجام"
                    value={row.date}
                    onChange={(date) => update(key, { date })}
                  />
                  <label>
                    از ساعت
                    <input
                      dir="ltr"
                      type="time"
                      value={row.from}
                      onChange={(event) => update(key, { from: event.target.value })}
                    />
                  </label>
                  <label>
                    تا ساعت
                    <input
                      dir="ltr"
                      type="time"
                      value={row.to === "24:00" ? "" : row.to}
                      disabled={row.to === "24:00"}
                      onChange={(event) => update(key, { to: event.target.value })}
                    />
                  </label>
                  <SearchableSelect
                    label="انجام‌دهنده"
                    value={row.performer_id}
                    onChange={(performer_id) => update(key, { performer_id })}
                    selectedLabel={context.work?.rows.find((item) => item.performer_id === row.performer_id)?.performer}
                    options={context.performers.map((person) => ({ id: person.id, title: person.name }))}
                  />
                  <label className="ticket-work-midnight">
                    <input
                      type="checkbox"
                      checked={row.to === "24:00"}
                      onChange={(event) => update(key, { to: event.target.checked ? "24:00" : "" })}
                    />{" "}
                    پایان در نیمه‌شب
                  </label>
                  <label>
                    توضیح ردیف
                    <input
                      value={row.note}
                      maxLength={2000}
                      onChange={(event) => update(key, { note: event.target.value })}
                    />
                  </label>
                </div>
                <div className="ticket-work-row-summary">
                  <output>مدت کاری خالص: {calculated ? formatWorkingMinutes(calculated.seconds / 60) : "—"}</output>
                  <Button
                    type="button"
                    icon={Trash2}
                    variant="secondary"
                    onClick={() => setRows((current) => current.filter((item) => item.key !== key))}
                  >
                    حذف ردیف
                  </Button>
                </div>
                {Object.entries(result?.deductions[index] ?? {}).map(([kind, seconds]) => (
                  <p key={kind} className="ticket-why">
                    {reasons[kind] ?? kind}: {formatWorkingMinutes(seconds / 60)} کسر شد.
                  </p>
                ))}
                {result?.errors[index] && (
                  <p className="ticket-error-text" role="alert">
                    {result.errors[index]}
                  </p>
                )}
              </fieldset>
            );
          })}
          <Button
            type="button"
            icon={Plus}
            variant="secondary"
            onClick={() => {
              const key = next.current++;
              setRows((current) => [...current, { key, row: blank("") }]);
            }}
          >
            افزودن ردیف
          </Button>
          <label>
            توضیح کلی انجام کار
            <textarea maxLength={2000} value={note} onChange={(event) => setNote(event.target.value)} />
          </label>
          {result?.late && (
            <label>
              دلیل ثبت پس‌از انجام
              <textarea
                required
                maxLength={2000}
                value={lateReason}
                onChange={(event) => setLateReason(event.target.value)}
              />
            </label>
          )}
          {correct && (
            <label>
              دلیل اصلاح
              <textarea required maxLength={2000} value={reason} onChange={(event) => setReason(event.target.value)} />
            </label>
          )}
          <section aria-label="پیش‌نمایش ثبت انجام کار" aria-live="polite">
            <p>جمع مدت کاری خالص: {result ? formatWorkingMinutes(result.seconds / 60) : "—"}</p>
            {result?.started_at && <p>شروع واقعی: {persianMoment(result.started_at)}</p>}
            {result?.ended_at && <p>پایان واقعی: {persianMoment(result.ended_at)}</p>}
            {!correct && <p>وضعیت پس از ثبت: انجام شده. ادامهٔ مراحل گردش‌کار از همین مرحله انجام می‌شود.</p>}
            {result?.warnings.map(({ date, performer }) => (
              <p key={`${date}-${performer}`} role="status">
                {performer} · {persianDate(date)}: مجموع مدت خالص از ساعت کاری روز بیشتر است.
              </p>
            ))}
            {preview.error && <p role="alert">{errorMessage(preview.error, "پیش‌نمایش دریافت نشد.")}</p>}
            {save.error && <p role="alert">{errorMessage(save.error, "ثبت انجام کار انجام نشد.")}</p>}
          </section>
          <footer>
            <Button type="button" variant="secondary" disabled={save.isPending} onClick={onClose}>
              انصراف
            </Button>
            <Button type="submit" disabled={!canSubmit || save.isPending}>
              {correct ? "ثبت اصلاح" : "ثبت انجام کار"}
            </Button>
          </footer>
        </>
      )}
    </form>
  );
}
