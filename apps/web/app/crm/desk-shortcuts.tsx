import { useState } from "react";
import { Link, useLocation } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ModalCore } from "@plane/ui";
import { DialogTitle } from "@headlessui/react";
import { BookmarkPlus, ExternalLink, Trash2 } from "lucide-react";
import { api, errorMessage } from "./api";
import { Button } from "./components";
import { useUIStore } from "./store";

type Shortcut = { to: string; title: string };
function useDeskShortcuts() {
  const slug = useUIStore((state) => state.workspaceSlug);
  return useQuery({
    queryKey: ["desk-shortcuts", slug],
    enabled: Boolean(slug),
    retry: false,
    queryFn: async ({ signal }): Promise<{ items: Shortcut[] }> =>
      (await api.get(`/api/workspaces/${slug}/desk-shortcuts/`, { signal })).data,
  });
}
function useChangeShortcut() {
  const slug = useUIStore((state) => state.workspaceSlug);
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ item, remove }: { item: Shortcut; remove?: boolean }) =>
      (
        await api.request<{ items: Shortcut[] }>({
          url: `/api/workspaces/${slug}/desk-shortcuts/`,
          method: remove ? "delete" : "post",
          data: item,
        })
      ).data,
    onSuccess: (data) => {
      client.setQueryData(["desk-shortcuts", slug], data);
      useUIStore.getState().toast("میانبرهای میز کار ذخیره شدند", "success");
    },
    onError: (error) => useUIStore.getState().toast(errorMessage(error, "ذخیرهٔ میانبر انجام نشد"), "error"),
  });
}

export function PinToDeskButton() {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [target, setTarget] = useState("");
  const mutation = useChangeShortcut();
  const openDialog = () => {
    const heading = (document.querySelector("main h1") || document.querySelector("main h2"))?.textContent?.trim();
    const tab = document.querySelector<HTMLElement>("main .tab-bar .active[data-desk-tab]");
    const url = new URL(location.pathname + location.search + location.hash, window.location.origin);
    if (tab?.dataset.deskTab) url.searchParams.set("desk_tab", tab.dataset.deskTab);
    setTarget(url.pathname + url.search + url.hash);
    setTitle(
      [heading || "میانبر صفحه", tab?.querySelector(".work-tab-label")?.textContent?.trim()]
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
            نام میانبر
            <input
              maxLength={100}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              disabled={mutation.isPending}
            />
          </label>
          <footer className="row-actions">
            <Button variant="secondary" disabled={mutation.isPending} onClick={() => setOpen(false)}>
              انصراف
            </Button>
            <Button type="submit" disabled={mutation.isPending || !title.trim()}>
              افزودن میانبر
            </Button>
          </footer>
        </form>
      </ModalCore>
    </>
  );
}

export function DeskShortcuts() {
  const query = useDeskShortcuts();
  const mutation = useChangeShortcut();
  if (!query.data?.items?.length) return null;
  return (
    <section className="panel desk-shortcuts" aria-label="دسترسی سریع میز کار">
      <h2>دسترسی سریع</h2>
      <div className="desk-shortcut-list">
        {query.data.items.map((item) => (
          <div key={item.to}>
            <Link to={item.to} data-tooltip={item.title}>
              <ExternalLink size={16} />
              <span className="crm-truncate">{item.title}</span>
            </Link>
            <button
              type="button"
              className="plain-icon"
              aria-label={`حذف میانبر ${item.title}`}
              disabled={mutation.isPending}
              onClick={() => mutation.mutate({ item, remove: true })}
            >
              <Trash2 size={15} />
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}
