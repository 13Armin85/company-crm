import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Popover, PopoverButton, PopoverPanel } from "@headlessui/react";
import { MoreHorizontal } from "lucide-react";

export function HeaderTools({ children }: { children: ReactNode }) {
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 600px)");
    const update = () => setCompact(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  if (!compact) return <>{children}</>;
  return (
    <Popover className="shell-mobile-tools">
      <PopoverButton className="icon-button" aria-label="ابزارهای بیشتر">
        <MoreHorizontal size={20} />
      </PopoverButton>
      <PopoverPanel
        anchor="bottom end"
        portal
        className="shell-mobile-tools-panel"
        aria-label="ابزارهای صفحه"
        dir="rtl"
      >
        {children}
      </PopoverPanel>
    </Popover>
  );
}
