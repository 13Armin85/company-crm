import { useSyncExternalStore } from "react";

const listeners = new Set<() => void>();
let tick = Date.now();
let timer: ReturnType<typeof setInterval> | undefined;
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  if (!timer) {
    tick = Date.now();
    timer = setInterval(() => {
      tick = Date.now();
      for (const notify of listeners) notify();
    }, 1000);
  }
  return () => {
    listeners.delete(listener);
    if (!listeners.size && timer) {
      clearInterval(timer);
      timer = undefined;
    }
  };
};
const snapshot = () => tick;
const serverSnapshot = () => 0;
const idleSubscribe = () => () => {};

const fa = (value: number) => value.toLocaleString("fa-IR", { useGrouping: false });
export function countdownParts(seconds: number) {
  const absolute = Math.abs(seconds);
  const days = Math.floor(absolute / 86400);
  const hours = Math.floor(absolute / 3600) % 24;
  const minutes = Math.floor(absolute / 60) % 60;
  const rest = absolute % 60;
  return {
    text: `${seconds < 0 ? "−" : ""}${days}:${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`,
    description: `${fa(days)} روز و ${fa(hours)} ساعت و ${fa(minutes)} دقیقه و ${fa(rest)} ثانیه${seconds < 0 ? " تأخیر" : ""}`,
  };
}

export function TicketCountdown({
  target,
  started,
  stopped,
  active = true,
  paused = false,
}: {
  target?: string | null;
  started?: string | null;
  stopped?: string | null;
  active?: boolean;
  paused?: boolean;
}) {
  const now = useSyncExternalStore(
    active && !stopped && (target || started) ? subscribe : idleSubscribe,
    snapshot,
    serverSnapshot
  );
  if ((!target && !started) || (!active && !stopped)) return null;
  const end = stopped ? Date.parse(stopped) : now;
  const seconds = Math.floor((target ? Date.parse(target) - end : end - Date.parse(started!)) / 1000);
  const { text, description } = countdownParts(Number.isFinite(seconds) ? seconds : 0);
  return (
    <time
      dir="ltr"
      className={seconds < 0 ? "ticket-error-text" : ""}
      aria-label={target ? "مهلت باقی‌مانده" : "زمان سپری‌شده"}
      tabIndex={0}
      data-tooltip={`${description}${stopped ? (paused ? " · متوقف تا شروع مجدد کار" : " · متوقف شده پس از پایان کار") : ""}`}
      title={description}
    >
      {text}
    </time>
  );
}
