import { useCallback } from "react";

/** A portalled menu must not paint at the floating engine's initial (0, 0). */
export function usePositionedPanel() {
  return useCallback((element: HTMLDivElement | null) => {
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
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, []);
}
