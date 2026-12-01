import type { ReactNode } from "react";

/** Single-line data value; the global overflow tooltip reveals clipped text. */
export function AutoScrollText({ children, title }: { children: ReactNode; title?: string }) {
  return (
    <span className="crm-auto-scroll" data-overflow-text={title}>
      {children}
    </span>
  );
}
