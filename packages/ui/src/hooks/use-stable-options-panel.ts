import { useCallback, useRef } from "react";

/** Reserve the option viewport once per opening, before floating placement runs.
 * Search, loading and virtual rows must not move the panel to the other side.
 * Headless UI still bounds the height and follows the trigger on resize/scroll.
 */
export function useStableOptionsPanel(height: number) {
  const latestHeight = useRef(height);
  latestHeight.current = height;
  return useCallback((element: HTMLElement | null) => {
    if (element) element.style.setProperty("--options-panel-height", `${latestHeight.current}px`);
  }, []);
}
