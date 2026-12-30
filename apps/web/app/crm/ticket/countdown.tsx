import { useMemo, useSyncExternalStore } from "react";
import type { WorkingClock } from "../types";

const listeners = new Set<() => void>();
let tick = Date.now();
let timer: ReturnType<typeof setInterval> | undefined;
const publishTick = () => {
  tick = Date.now();
  for (const notify of listeners) notify();
};
const visibility = () => {
  if (timer) {
    clearInterval(timer);
    timer = undefined;
  }
  if (listeners.size && !document.hidden) {
    publishTick();
    timer = setInterval(publishTick, 1000);
  }
};
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  if (listeners.size === 1) {
    tick = Date.now();
    document.addEventListener("visibilitychange", visibility);
    if (!document.hidden) timer = setInterval(publishTick, 1000);
  }
  return () => {
    listeners.delete(listener);
    if (!listeners.size) document.removeEventListener("visibilitychange", visibility);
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
  return preparedClockSeconds(prepareWorkingClock(clock), now);
}
export function prepareWorkingClock(clock: WorkingClock) {
  return {
    ...clock,
    sampled: Date.parse(clock.sampled_at),
    until: Date.parse(clock.valid_until),
    windows: clock.windows.map(([a, b]) => [Date.parse(a), Date.parse(b)] as const),
  };
}
function preparedClockSeconds(clock: ReturnType<typeof prepareWorkingClock>, now: number) {
  const sampled = clock.sampled;
  const end = Math.max(sampled, Math.min(now, clock.until));
  const elapsed = clock.running
    ? clock.windows.reduce((sum, [a, b]) => sum + Math.max(0, Math.min(end, b) - Math.max(sampled, a)), 0) / 1000
    : 0;
  return Math.floor(clock.seconds + clock.direction * elapsed);
}

const persianNumber = new Intl.NumberFormat("fa-IR", { useGrouping: false });
const fa = (value: number) => persianNumber.format(value);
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

export function formatClockTime(seconds: number) {
  const absolute = Math.abs(seconds);
  return `${seconds < 0 ? "−" : ""}${Math.floor(absolute / 3600)}:${String(Math.floor(absolute / 60) % 60).padStart(2, "0")}:${String(absolute % 60).padStart(2, "0")}`;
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
  const prepared = useMemo(() => (clock ? prepareWorkingClock(clock) : undefined), [clock]);
  const timestamps = useMemo(
    () => ({
      target: target ? Date.parse(target) : undefined,
      started: started ? Date.parse(started) : undefined,
      stopped: stopped ? Date.parse(stopped) : undefined,
    }),
    [target, started, stopped]
  );
  const now = useSyncExternalStore(
    active && !stopped && (clock ? clock.running : target || started) ? subscribe : idleSubscribe,
    snapshot,
    serverSnapshot
  );
  if ((!clock && !target && !started) || (!active && !stopped && !clock)) return null;
  const end = timestamps.stopped ?? now;
  const seconds = prepared
    ? preparedClockSeconds(prepared, now || prepared.sampled)
    : Math.floor((timestamps.target != null ? timestamps.target - end : end - timestamps.started!) / 1000);
  const parts = countdownParts(Number.isFinite(seconds) ? seconds : 0);
  const text = clock ? formatClockTime(seconds) : parts.text;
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
