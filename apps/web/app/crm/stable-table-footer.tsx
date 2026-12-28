import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

/** Empty/loading pages retain the pager's space so bottom-of-page scroll cannot collapse. */
export function StableTableFooter({ children }: { children: ReactNode }) {
  const content = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  useEffect(() => {
    const element = content.current;
    if (!element) return;
    const measure = () => {
      const next = Math.ceil(element.getBoundingClientRect().height);
      if (next > 0) setHeight((previous) => (previous === next ? previous : next));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return (
    <div style={{ minHeight: height || undefined }}>
      <div ref={content}>{children}</div>
    </div>
  );
}
