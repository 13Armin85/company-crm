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

export function TicketCountdown({
  target,
  started,
  stopped,
  active = true,
}: {
  target?: string | null;
  started?: string | null;
  stopped?: string | null;
  active?: boolean;
}) {
  const now = useSyncExternalStore(
    active && !stopped && (target || started) ? subscribe : idleSubscribe,
    snapshot,
    serverSnapshot
  );
  if ((!target && !started) || (!active && !stopped)) return null;
  const end = stopped ? Date.parse(stopped) : now;
  const seconds = Math.floor((target ? Date.parse(target) - end : end - Date.parse(started!)) / 1000);
  const absolute = Math.abs(seconds);
  const hours = Math.floor(absolute / 3600);
  const text = `${seconds < 0 ? "−" : ""}${String(hours).padStart(2, "0")}:${String(Math.floor(absolute / 60) % 60).padStart(2, "0")}:${String(absolute % 60).padStart(2, "0")}`;
  return (
    <time
      dir="ltr"
      className={seconds < 0 ? "ticket-error-text" : ""}
      aria-label={target ? "مهلت باقی‌مانده" : "زمان سپری‌شده"}
      title={stopped ? "متوقف شده پس از پایان کار" : target ? "مهلت باقی‌مانده" : "زمان سپری‌شده"}
    >
      {text}
    </time>
  );
}
