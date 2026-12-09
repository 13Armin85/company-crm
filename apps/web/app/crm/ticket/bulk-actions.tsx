import { useState } from "react";
import { SearchableSelect } from "@plane/ui";
import { Button } from "../components/primitives";
import { AccessModal } from "../access/components";
import { useMembers, useWorkspaceAccess } from "../api";
import { useBulkTickets } from "../api/ticket-actions";
import { WORK_STATUS_LABELS } from "../work-statuses";
import { ErrorNotice } from "../error-state";
import { errorMessage } from "../api";
import "../../../styles/ticket-bulk.css";

export function BulkTicketActions({ ids, onClear }: { ids: string[]; onClear: () => void }) {
  const { data: access } = useWorkspaceAccess();
  const [action, setAction] = useState<"refer" | "status">();
  const [recipient, setRecipient] = useState("");
  const [status, setStatus] = useState("");
  const [reason, setReason] = useState("");
  const members = useMembers(undefined, undefined, action === "refer");
  const mutation = useBulkTickets();
  if (!ids.length) return null;
  const close = () => {
    if (!mutation.isPending) setAction(undefined);
  };
  return (
    <>
      <div className="ticket-bulk-toolbar" role="region" aria-label="عملیات گروهی تیکت‌ها">
        <strong>{ids.length.toLocaleString("fa-IR")} انتخاب شده</strong>
        {access?.can("Issue.Status.Edit") && (
          <Button
            variant="secondary"
            onClick={() => {
              mutation.reset();
              setAction("status");
            }}
          >
            تغییر وضعیت گروهی
          </Button>
        )}
        <Button
          variant="secondary"
          onClick={() => {
            mutation.reset();
            setAction("refer");
          }}
        >
          ارجاع گروهی
        </Button>
        <Button variant="ghost" onClick={onClear}>
          لغو انتخاب
        </Button>
      </div>
      {action && (
        <AccessModal
          title={action === "refer" ? "ارجاع گروهی تیکت‌ها" : "تغییر وضعیت گروهی"}
          busy={mutation.isPending}
          onClose={close}
        >
          <form
            className="ticket-bulk-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (mutation.isPending || ids.length > 50 || (action === "refer" ? !recipient : !status)) return;
              mutation.mutate(
                { ids, action, ...(action === "refer" ? { user_id: recipient, reason } : { status }) },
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
              تغییر روی {ids.length.toLocaleString("fa-IR")} تیکت اعمال می‌شود. در صورت نامعتبر بودن حتی یک مورد، هیچ
              تغییری ثبت نمی‌شود.
            </p>
            {action === "refer" ? (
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
                <p>گیرنده باید برای همهٔ تیکت‌های پروژه‌ای انتخاب‌شده، عضو همان پروژه باشد.</p>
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
                ids.length > 50
                  ? "در هر عملیات حداکثر ۵۰ تیکت انتخاب کنید."
                  : mutation.error && errorMessage(mutation.error, "عملیات انجام نشد.")
              }
            />
            <footer>
              <Button
                type="submit"
                disabled={mutation.isPending || ids.length > 50 || (action === "refer" ? !recipient : !status)}
              >
                ثبت تغییرات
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
