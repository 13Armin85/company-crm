import { useSyncExternalStore } from "react";
import type { WorkingClock } from "../types";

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

export function workingClockSeconds(clock: WorkingClock, now: number) {
  const sampled = Date.parse(clock.sampled_at);
  const end = Math.max(sampled, Math.min(now, Date.parse(clock.valid_until)));
  const elapsed = clock.running
    ? clock.windows.reduce(
        (sum, [a, b]) => sum + Math.max(0, Math.min(end, Date.parse(b)) - Math.max(sampled, Date.parse(a))),
        0
      ) / 1000
    : 0;
  return Math.floor(clock.seconds + clock.direction * elapsed);
}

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
  clock,
}: {
  target?: string | null;
  started?: string | null;
  stopped?: string | null;
  active?: boolean;
  paused?: boolean;
  clock?: WorkingClock | null;
}) {
  const now = useSyncExternalStore(
    active && !stopped && (clock || target || started) ? subscribe : idleSubscribe,
    snapshot,
    serverSnapshot
  );
  if ((!clock && !target && !started) || (!active && !stopped && !clock)) return null;
  const end = stopped ? Date.parse(stopped) : now;
  const seconds = clock
    ? workingClockSeconds(clock, now || Date.parse(clock.sampled_at))
    : Math.floor((target ? Date.parse(target) - end : end - Date.parse(started!)) / 1000);
  const parts = countdownParts(Number.isFinite(seconds) ? seconds : 0);
  const text = clock
    ? `${seconds < 0 ? "−" : ""}${Math.floor(Math.abs(seconds) / 3600)}:${String(Math.floor(Math.abs(seconds) / 60) % 60).padStart(2, "0")}:${String(Math.abs(seconds) % 60).padStart(2, "0")}`
    : parts.text;
  const description = clock
    ? `${fa(Math.floor(Math.abs(seconds) / 3600))} ساعت و ${fa(Math.floor(Math.abs(seconds) / 60) % 60)} دقیقه و ${fa(Math.abs(seconds) % 60)} ثانیهٔ کاری${seconds < 0 ? " تأخیر" : ""}`
    : parts.description;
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
