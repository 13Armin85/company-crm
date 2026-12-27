import { useCallback, useRef } from "react";

/** A portalled menu must not paint at the floating engine's initial (0, 0). */
export function usePositionedPanel() {
  const cleanup = useRef<(() => void) | null>(null);
  return useCallback((element: HTMLDivElement | null) => {
    // Composed refs may ignore React 19's returned disposer and send null.
    cleanup.current?.();
    cleanup.current = null;
    if (!element) return;
    let frame = 0;
    const reveal = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const top = Number.parseFloat(element.style.top);
        const left = Number.parseFloat(element.style.left);
        if (element.isConnected && Number.isFinite(top) && Number.isFinite(left) && (top !== 0 || left !== 0)) {
          element.dataset.positionReady = "true";
        }
      });
    };
    const observer = new MutationObserver(reveal);
    observer.observe(element, { attributes: true, attributeFilter: ["style"] });
    reveal();
    let disposed = false;
    const dispose = () => {
      if (disposed) return;
      disposed = true;
      observer.disconnect();
      cancelAnimationFrame(frame);
      if (cleanup.current === dispose) cleanup.current = null;
    };
    cleanup.current = dispose;
    return dispose;
  }, []);
}
