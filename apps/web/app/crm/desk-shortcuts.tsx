import { useState } from "react";
import { Link, useLocation } from "react-router";
import { ModalCore } from "@plane/ui";
import { DialogTitle } from "@headlessui/react";
import { BookmarkPlus, Bookmark, X } from "lucide-react";
import { Button } from "./components";
import { useChangeDeskShortcut, useDeskShortcuts } from "./api/desk-shortcuts";
import { useNavigationDocument } from "./navigation";
import { categoryUrl } from "./navigation-paths";
import { deskShortcutHref, isDeskShortcutActive } from "./desk-shortcut-paths";
import "../../styles/desk-sidebar.css";

export function PinToDeskButton() {
  const location = useLocation();
  const navigation = useNavigationDocument();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [target, setTarget] = useState("");
  const mutation = useChangeDeskShortcut();
  const openDialog = () => {
    const heading = (document.querySelector("main h1") || document.querySelector("main h2"))?.textContent?.trim();
    const tab = document.querySelector<HTMLElement>("main .tab-bar .active[data-desk-tab]");
    const url = new URL(
      categoryUrl(navigation, location.pathname + location.search + location.hash),
      window.location.origin
    );
    if (tab?.dataset.deskTab) url.searchParams.set("desk_tab", tab.dataset.deskTab);
    setTarget(url.pathname + url.search + url.hash);
    setTitle(
      [heading || "تب صفحه", tab?.querySelector(".work-tab-label")?.textContent?.trim()]
        .filter(Boolean)
        .join(" · ")
        .slice(0, 100)
    );
    setOpen(true);
  };
  return (
    <>
      <button
        className="plain-icon"
        type="button"
        title="افزودن به میز کار"
        aria-label="افزودن به میز کار"
        onClick={openDialog}
      >
        <BookmarkPlus size={19} />
      </button>
      <ModalCore isOpen={open} handleClose={() => !mutation.isPending && setOpen(false)} className="create-modal">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            mutation.mutate({ item: { title: title.trim(), to: target } }, { onSuccess: () => setOpen(false) });
          }}
        >
          <DialogTitle as="h2">افزودن به میز کار</DialogTitle>
          <label>
            نام تب در میز کار
            <input
              maxLength={100}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              disabled={mutation.isPending}
            />
          </label>
          <footer className="desk-pin-actions">
            <Button variant="secondary" disabled={mutation.isPending} onClick={() => setOpen(false)}>
              انصراف
            </Button>
            <Button type="submit" disabled={mutation.isPending || !title.trim()}>
              افزودن به میز کار
            </Button>
          </footer>
        </form>
      </ModalCore>
    </>
  );
}

export function DeskSidebarLinks({ onNavigate }: { onNavigate: () => void }) {
  const query = useDeskShortcuts();
  const mutation = useChangeDeskShortcut();
  const location = useLocation();
  if (!query.data?.items?.length) return null;
  return (
    <>
      {query.data.items.map((item) => (
        <div key={item.to} className="desk-sidebar-item">
          <Link
            to={deskShortcutHref(item.to)}
            data-tooltip={item.title}
            onClick={onNavigate}
            className={`shell-link${isDeskShortcutActive(item, location.pathname + location.search) ? " active" : ""}`}
            aria-current={isDeskShortcutActive(item, location.pathname + location.search) ? "page" : undefined}
          >
            <Bookmark size={17} aria-hidden="true" />
            <span className="crm-truncate">{item.title}</span>
          </Link>
          <button
            type="button"
            className="desk-sidebar-remove"
            aria-label={`برداشتن از میز کار: ${item.title}`}
            disabled={mutation.isPending}
            onClick={() => mutation.mutate({ item, remove: true })}
          >
            <X size={14} />
          </button>
        </div>
      ))}
    </>
  );
}
