/** Ticket-level extension requests waiting for my decision (same "waiting for me" inbox as ticket 4). */
import { useState } from "react";
import { Link } from "react-router";
import { useTicketExtensionInbox } from "../api/ticket";
import type { InboxExtension } from "../api/ticket";
import { errorMessage, useWorkspaceAccess } from "../api";
import { Button, Skeleton } from "../components";
import { ErrorState } from "../error-state";
import { formatWorkingMinutes } from "../workflow/model";
import { faDigits } from "./model";
import { ExtensionNotification } from "./deadline-actions";

function Row({ row }: { row: InboxExtension }) {
  const [opened, setOpened] = useState(false);
  return (
    <li className="ticket-inbox-row">
      <div>
        <Link to={`/entities/ticket/${row.issue_id}`}>
          <bdi>{row.issue_number}</bdi> · {row.issue_name}
        </Link>
        <small>
          {row.requested_by} · {formatWorkingMinutes(row.minutes)} · {row.reason}
        </small>
        <span>
          موعد فعلی {row.previous_target_text} ← پیشنهادی {row.requested_target_text}
        </span>
        <small>{row.status_title}</small>
        {row.history.length > 0 && <small>تمدیدهای قبلی: {faDigits(row.history.length)}</small>}
      </div>
      <Button variant="secondary" onClick={() => setOpened(true)}>
        {row.status === "pending" ? "بررسی درخواست" : "مشاهدهٔ نتیجه"}
      </Button>
      {opened && <ExtensionNotification id={row.issue_id} extensionId={row.id} onClose={() => setOpened(false)} />}
    </li>
  );
}

export function TicketExtensionInbox() {
  const [status, setStatus] = useState("pending");
  const { data: access } = useWorkspaceAccess();
  const canReview = access?.can("Ticket.Extension.Review") === true;
  const inbox = useTicketExtensionInbox(canReview, status);
  if (!canReview) return null;
  if (inbox.isLoading) return <Skeleton rows={2} />;
  if (inbox.isError)
    return (
      <ErrorState
        message={errorMessage(inbox.error, "دریافت درخواست‌های تمدید انجام نشد")}
        onRetry={() => void inbox.refetch()}
      />
    );
  return (
    <section className="workflow-inbox" aria-labelledby="ticket-extension-inbox">
      <h2 id="ticket-extension-inbox">درخواست‌های تمدید موعد تیکت</h2>
      <label>
        وضعیت درخواست‌ها{" "}
        <select
          aria-label="وضعیت درخواست‌های افزایش مهلت"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          <option value="pending">منتظر بررسی</option>
          <option value="all">همهٔ درخواست‌ها</option>
          <option value="approved">تأییدشده</option>
          <option value="rejected">ردشده</option>
        </select>
      </label>
      {!inbox.data?.length && <p className="workflow-muted">درخواست تمدیدی منتظر بررسی شما نیست.</p>}
      <ul className="ticket-list">
        {inbox.data?.map((row) => (
          <Row key={row.id} row={row} />
        ))}
      </ul>
    </section>
  );
}
