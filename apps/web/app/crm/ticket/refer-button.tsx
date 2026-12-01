import { useState } from "react";
import { Share2 } from "lucide-react";
import { useTicketCard } from "../api/ticket";
import { Button } from "../components";
import { TicketRowDialog } from "./row-dialogs";

export function TicketReferButton({ id }: { id: string }) {
  const [open, setOpen] = useState(false);
  const { data: card } = useTicketCard(id);
  if (!card?.can.refer || card.read_only) return null;
  return (
    <>
      <Button icon={Share2} variant="secondary" disabled={Boolean(card.active_referral)} onClick={() => setOpen(true)}>
        ارجاع
      </Button>
      {open && <TicketRowDialog issueId={id} kind="refer" onClose={() => setOpen(false)} />}
    </>
  );
}
