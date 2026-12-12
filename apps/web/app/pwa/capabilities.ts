export interface InstallPromptEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}
export function isAppleMobile(userAgent: string, platform: string, touches: number) {
  return /iPad|iPhone|iPod/.test(userAgent) || (platform === "MacIntel" && touches > 1);
}
export function secureAppUrl(current: string): string {
  const url = new URL(current);
  url.protocol = "https:";
  if (url.port === "2026") url.port = "2027";
  return url.href;
}
export function canApplyUpdate(dirtyForms: readonly string[], pending: boolean) {
  return dirtyForms.length === 0 && !pending;
}

export function visibleViewport(viewport: { height: number; offsetTop: number; scale: number }) {
  if (!Number.isFinite(viewport.height) || viewport.height <= 0 || Math.abs(viewport.scale - 1) > 0.01) return null;
  return { height: `${Math.round(viewport.height)}px`, top: `${Math.max(0, Math.round(viewport.offsetTop))}px` };
}
