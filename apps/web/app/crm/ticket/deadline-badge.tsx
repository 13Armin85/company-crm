/** Compact deadline state on table rows and kanban cards (color + icon + text). */
import { AlertTriangle, CheckCircle2, Clock, PauseCircle } from "lucide-react";
import { BADGE_LABELS } from "./model";
import { TicketCountdown } from "./countdown";
import type { WorkingClock } from "../types";

const ICONS = {
  running: Clock,
  near_due: AlertTriangle,
  overdue: AlertTriangle,
  closed: CheckCircle2,
  not_started: PauseCircle,
  paused: PauseCircle,
};
const TONES: Record<string, string> = {
  info: "info",
  warning: "warning",
  danger: "danger",
  success: "success",
  neutral: "neutral",
};

export function TicketDeadlineBadge({
  badge,
}: {
  badge?: {
    state: string;
    target_text: string;
    clock_target?: string | null;
    stopped_at?: string | null;
    clock?: WorkingClock | null;
  };
}) {
  if (!badge) return null;
  const meta = BADGE_LABELS[badge.state];
  if (!meta) return null;
  const Icon = ICONS[badge.state as keyof typeof ICONS] ?? Clock;
  return (
    <span
      className={`ticket-deadline-badge ticket-pill-${TONES[meta.tone]}`}
      title={badge.target_text ? `موعد: ${badge.target_text}` : undefined}
    >
      <Icon size={12} aria-hidden />
      {meta.label}
      <TicketCountdown
        clock={badge.clock}
        target={badge.clock_target}
        stopped={badge.stopped_at}
        active={["running", "near_due", "overdue"].includes(badge.state)}
        paused={badge.state === "paused"}
      />
    </span>
  );
}
