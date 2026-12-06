import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

type TooltipState = { text: string; left: number; top: number; above: boolean };

export function isOverflowingText(
  element: Pick<HTMLElement, "clientWidth" | "scrollWidth" | "clientHeight" | "scrollHeight">,
  style: Pick<CSSStyleDeclaration, "textOverflow" | "webkitLineClamp">
) {
  return (
    (style.textOverflow === "ellipsis" && element.clientWidth > 0 && element.scrollWidth > element.clientWidth + 1) ||
    (style.webkitLineClamp !== "none" &&
      style.webkitLineClamp !== "" &&
      element.clientHeight > 0 &&
      element.scrollHeight > element.clientHeight + 1)
  );
}

export function tooltipPlacement(
  rect: Pick<DOMRect, "left" | "right" | "top" | "bottom">,
  viewportWidth: number,
  viewportHeight: number
) {
  const width = Math.min(420, viewportWidth - 24);
  const left = Math.max(12, Math.min(rect.left + (rect.right - rect.left - width) / 2, viewportWidth - width - 12));
  const above = viewportHeight - rect.bottom < 230 && rect.top > viewportHeight - rect.bottom;
  return { left, top: above ? rect.top - 10 : rect.bottom + 10, above };
}

/** One hover layer for all clipped labels, including tables rendered after navigation. */
export function OverflowTooltip() {
  const [tooltip, setTooltip] = useState<TooltipState | null>(null);
  const active = useRef<HTMLElement | null>(null);
  const nativeTitle = useRef<{ element: HTMLElement; value: string } | null>(null);

  useEffect(() => {
    const hide = () => {
      if (nativeTitle.current) {
        nativeTitle.current.element.setAttribute("title", nativeTitle.current.value);
        nativeTitle.current = null;
      }
      active.current = null;
      setTooltip(null);
    };
    const show = (target: EventTarget | null) => {
      if (!(target instanceof Element)) return;
      if (target.closest(".overflow-tooltip")) return;
      let element: Element | null = target;
      while (element && element !== document.body) {
        if (element instanceof HTMLElement && !element.closest("[data-overflow-ignore]")) {
          const style = getComputedStyle(element);
          if (element.dataset.tooltip || isOverflowingText(element, style)) {
            if (active.current === element) return;
            const text = element.dataset.tooltip || element.dataset.overflowText || element.textContent?.trim();
            if (!text) return;
            hide();
            active.current = element;
            const titled = element.closest<HTMLElement>("[title]");
            if (titled) {
              nativeTitle.current = { element: titled, value: titled.title };
              titled.removeAttribute("title");
            }
            setTooltip({
              text,
              ...tooltipPlacement(element.getBoundingClientRect(), window.innerWidth, window.innerHeight),
            });
            return;
          }
        }
        element = element.parentElement;
      }
      hide();
    };
    const leave = (event: MouseEvent | FocusEvent) => {
      if (active.current && event.relatedTarget instanceof Node && active.current.contains(event.relatedTarget)) return;
      if (event.relatedTarget instanceof Element && event.relatedTarget.closest(".overflow-tooltip")) return;
      hide();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") hide();
    };
    const scroll = (event: Event) => {
      if (event.target instanceof Element && event.target.closest(".overflow-tooltip")) return;
      hide();
    };
    const enterMouse = (event: MouseEvent) => show(event.target);
    const enterFocus = (event: FocusEvent) => show(event.target);
    document.addEventListener("mouseover", enterMouse);
    document.addEventListener("focusin", enterFocus);
    document.addEventListener("mouseout", leave);
    document.addEventListener("focusout", leave);
    document.addEventListener("scroll", scroll, true);
    window.addEventListener("resize", hide);
    document.addEventListener("keydown", escape);
    return () => {
      if (nativeTitle.current) nativeTitle.current.element.setAttribute("title", nativeTitle.current.value);
      document.removeEventListener("mouseover", enterMouse);
      document.removeEventListener("focusin", enterFocus);
      document.removeEventListener("mouseout", leave);
      document.removeEventListener("focusout", leave);
      document.removeEventListener("scroll", scroll, true);
      window.removeEventListener("resize", hide);
      document.removeEventListener("keydown", escape);
    };
  }, []);

  if (!tooltip) return null;
  return createPortal(
    <div
      className={`overflow-tooltip${tooltip.above ? " is-above" : ""}`}
      role="tooltip"
      dir="auto"
      style={{ left: tooltip.left, top: tooltip.top }}
    >
      {tooltip.text}
    </div>,
    document.body
  );
}
