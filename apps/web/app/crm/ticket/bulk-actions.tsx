import { useEffect, useState } from "react";
import { SearchableSelect } from "@plane/ui";
import { Button } from "../components/primitives";
import { AccessModal } from "../access/components";
import { useMembers, useWorkspaceAccess } from "../api";
import { useBulkTickets } from "../api/ticket-actions";
import { WORK_STATUS_LABELS } from "../work-statuses";
import { ErrorNotice } from "../error-state";
import { errorMessage } from "../api";
import "../../../styles/ticket-bulk.css";

export function BulkTicketToolbar({
  count,
  canChangeStatus,
  busy,
  onStatus,
  onRefer,
  onClear,
}: {
  count: number;
  canChangeStatus: boolean;
  busy: boolean;
  onStatus: () => void;
  onRefer: () => void;
  onClear: () => void;
}) {
  return (
    <div className="ticket-bulk-toolbar" role="region" aria-label="عملیات گروهی تیکت‌ها">
      <strong role="status">{count ? `${count.toLocaleString("fa-IR")} انتخاب شده` : "انتخاب چندتایی"}</strong>
      {!count && <span className="ticket-bulk-hint">از ستون «انتخاب»، ردیف‌ها را تیک بزنید.</span>}
      {canChangeStatus && (
        <Button variant="secondary" disabled={busy || !count} onClick={onStatus}>
          تغییر وضعیت گروهی
        </Button>
      )}
      <Button variant="secondary" disabled={busy || !count} onClick={onRefer}>
        ارجاع گروهی
      </Button>
      {count > 0 && (
        <Button variant="ghost" disabled={busy} onClick={onClear}>
          لغو انتخاب
        </Button>
      )}
    </div>
  );
}

export function BulkTicketActions({
  ids,
  onClear,
  onBusyChange,
}: {
  ids: string[];
  onClear: () => void;
  onBusyChange?: (busy: boolean) => void;
}) {
  const { data: access } = useWorkspaceAccess();
  const [action, setAction] = useState<{ kind: "refer" | "status"; ids: string[] }>();
  const batchIds = action?.ids ?? [];
  const [recipient, setRecipient] = useState("");
  const [status, setStatus] = useState("");
  const [reason, setReason] = useState("");
  const members = useMembers(undefined, undefined, action?.kind === "refer");
  const mutation = useBulkTickets();
  useEffect(() => onBusyChange?.(mutation.isPending), [mutation.isPending, onBusyChange]);
  const close = () => {
    if (!mutation.isPending) setAction(undefined);
  };
  return (
    <>
      <BulkTicketToolbar
        count={ids.length}
        canChangeStatus={access?.can("Issue.Status.Edit") === true}
        busy={mutation.isPending}
        onStatus={() => {
          mutation.reset();
          setAction({ kind: "status", ids: [...ids] });
        }}
        onRefer={() => {
          mutation.reset();
          setAction({ kind: "refer", ids: [...ids] });
        }}
        onClear={() => {
          setAction(undefined);
          onClear();
        }}
      />
      {action && batchIds.length > 0 && (
        <AccessModal
          title={action.kind === "refer" ? "ارجاع گروهی تیکت‌ها" : "تغییر وضعیت گروهی"}
          busy={mutation.isPending}
          onClose={close}
        >
          <form
            className="ticket-bulk-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (mutation.isPending || batchIds.length > 50 || (action.kind === "refer" ? !recipient : !status))
                return;
              mutation.mutate(
                {
                  ids: batchIds,
                  action: action.kind,
                  ...(action.kind === "refer" ? { user_id: recipient, reason } : { status }),
                },
                {
                  onSuccess: () => {
                    setAction(undefined);
                    onClear();
                  },
                }
              );
            }}
          >
            <p>
              تغییر روی {batchIds.length.toLocaleString("fa-IR")} تیکت اعمال می‌شود. در صورت نامعتبر بودن حتی یک مورد،
              هیچ تغییری ثبت نمی‌شود.
            </p>
            {action.kind === "refer" ? (
              <>
                <SearchableSelect
                  label="گیرنده"
                  value={recipient}
                  onChange={setRecipient}
                  disabled={members.isLoading || mutation.isPending}
                  options={(members.data || []).map((member) => ({ id: member.id, title: member.displayName }))}
                />
                <label>
                  دلیل ارجاع
                  <textarea maxLength={2000} value={reason} onChange={(event) => setReason(event.target.value)} />
                </label>
                <p>گیرنده باید برای همهٔ تیکت‌های انتخاب‌شده مجاز باشد؛ مقصد گردش‌کار نیز بررسی می‌شود.</p>
              </>
            ) : (
              <SearchableSelect
                label="وضعیت جدید"
                value={status}
                onChange={setStatus}
                options={Object.entries(WORK_STATUS_LABELS).map(([id, title]) => ({ id, title }))}
              />
            )}
            <ErrorNotice
              message={
                batchIds.length > 50
                  ? "در هر عملیات حداکثر ۵۰ تیکت انتخاب کنید."
                  : mutation.error && errorMessage(mutation.error, "عملیات انجام نشد.")
              }
            />
            <footer>
              <Button
                type="submit"
                disabled={
                  mutation.isPending || batchIds.length > 50 || (action.kind === "refer" ? !recipient : !status)
                }
              >
                {mutation.isPending ? `در حال ثبت ${batchIds.length.toLocaleString("fa-IR")} تیکت…` : "ثبت تغییرات"}
              </Button>
              <Button variant="secondary" disabled={mutation.isPending} onClick={close}>
                انصراف
              </Button>
            </footer>
          </form>
        </AccessModal>
      )}
    </>
  );
}
