import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { RefObject } from "react";
import { Popover, PopoverButton, PopoverPanel } from "@headlessui/react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowDownWideNarrow, ArrowUpWideNarrow, ChevronDown, Search } from "lucide-react";
import { useDebouncedValue } from "../table-query";
import { persianDate } from "../utils";

export type ColumnOption = { id: string; label: string };
export type ColumnSelections = Record<string, string[]>;
export const workColumnFields: Record<string, string> = {
  "native:عنوان کار": "title",
  "native:شناسه": "reference",
  "native:پروژه": "project",
  "native:تاریخ تیکت": "ticket_date",
  "native:دسته‌بندی تیکت": "ticket_type",
  "native:وضعیت": "status",
  "native:اولویت": "priority",
  "native:مهلت انجام": "deadline",
  "native:تاریخ پایان تیکت": "end",
  "native:مسئول": "assignee",
  "native:گیرنده": "assignee",
  "native:ایجادکنندهٔ تیکت": "creator",
  "native:تاریخ ایجاد تیکت": "created",
  "engine:title": "title",
  "engine:project": "project",
  "engine:assignee": "assignee",
  "engine:ticket_assignees": "assignee",
  "engine:ticket_state": "status",
  "engine:task_status": "status",
  "engine:priority": "priority",
};
export const columnFilterField = (field: string) =>
  workColumnFields[field] || (field.startsWith("engine:") ? field : undefined);
export const TableColumnFilterContext = createContext<{
  cacheKey: string;
  selected: ColumnSelections;
  onChange: (field: string, values: string[]) => void;
  load: (
    field: string,
    search: string,
    page: number,
    signal: AbortSignal
  ) => Promise<{ options: ColumnOption[]; more: boolean; page: number }>;
} | null>(null);

function OptionList({
  options,
  draft,
  setDraft,
}: {
  options: ColumnOption[];
  draft: string[];
  setDraft: (values: string[]) => void;
}) {
  return (
    <div className="table-column-options">
      {options.map((option) => (
        <label key={option.id}>
          <input
            type="checkbox"
            checked={draft.includes(option.id)}
            onChange={(event) =>
              setDraft(event.target.checked ? [...draft, option.id] : draft.filter((id) => id !== option.id))
            }
          />
          <span>{option.label}</span>
        </label>
      ))}
      {!options.length && <p>گزینه‌ای پیدا نشد.</p>}
    </div>
  );
}

function RemoteOptions({
  field,
  search,
  draft,
  setDraft,
}: {
  field: string;
  search: string;
  draft: string[];
  setDraft: (values: string[]) => void;
}) {
  const context = useContext(TableColumnFilterContext)!;
  const query = useDebouncedValue(search);
  const data = useInfiniteQuery({
    queryKey: ["work-column-options", context.cacheKey, field, query],
    initialPageParam: 1,
    queryFn: ({ pageParam, signal }) => context.load(field, query, pageParam, signal),
    getNextPageParam: (last) => (last.more ? last.page + 1 : undefined),
    retry: false,
    staleTime: 15000,
  });
  const options = (data.data?.pages.flatMap((page) => page.options) || []).map((option) => ({
    id: option.id,
    label:
      (field === "created" || field === "end") && option.id !== "__empty__"
        ? persianDate(option.label, { year: "numeric" })
        : field === "deadline" && option.id !== "__empty__"
          ? `${(Number(option.id) / 1440).toLocaleString("fa-IR", { maximumFractionDigits: 2 })} روز`
          : option.label,
  }));
  return (
    <>
      {data.isPending ? (
        <p role="status">در حال دریافت گزینه‌ها…</p>
      ) : data.isError ? (
        <div role="alert">
          <p>دریافت گزینه‌ها انجام نشد.</p>
          <button type="button" onClick={() => void data.refetch()}>
            تلاش دوباره
          </button>
        </div>
      ) : (
        <OptionList options={options} draft={draft} setDraft={setDraft} />
      )}
      {data.hasNextPage && (
        <button type="button" disabled={data.isFetchingNextPage} onClick={() => void data.fetchNextPage()}>
          گزینه‌های بیشتر
        </button>
      )}
    </>
  );
}

function FilterBody({
  field,
  options,
  selected,
  onApply,
  close,
  onSort,
  anchor,
}: {
  field: string;
  options: ColumnOption[] | (() => ColumnOption[]);
  selected: string[];
  onApply: (values: string[]) => void;
  close: (target?: HTMLElement) => void;
  onSort: (direction: "asc" | "desc") => void;
  anchor: RefObject<HTMLButtonElement | null>;
}) {
  const context = useContext(TableColumnFilterContext);
  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState(selected);
  const remote = context && columnFilterField(field);
  const localOptions = useMemo(() => (typeof options === "function" ? options() : options), [options]);
  useEffect(() => {
    if (!anchor.current || !window.IntersectionObserver) return;
    const observer = new IntersectionObserver(([entry]) => {
      // Dismiss when scrolling hides the heading; focusing it would undo the scroll.
      if (!entry.isIntersecting) close(document.body);
    });
    observer.observe(anchor.current);
    return () => observer.disconnect();
  }, [anchor, close]);
  return (
    <>
      <small>مرتب‌سازی ردیف‌های این صفحه</small>
      <div className="table-column-sort">
        <button
          type="button"
          onClick={() => {
            onSort("asc");
            close();
          }}
        >
          <ArrowUpWideNarrow size={15} />
          صعودی
        </button>
        <button
          type="button"
          onClick={() => {
            onSort("desc");
            close();
          }}
        >
          <ArrowDownWideNarrow size={15} />
          نزولی
        </button>
      </div>
      <label className="table-column-search">
        <Search size={15} />
        <input
          aria-label="جستجو در گزینه‌های ستون"
          placeholder="جستجو…"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </label>
      <div className="table-column-results">
        {remote ? (
          <RemoteOptions field={remote} search={search} draft={draft} setDraft={setDraft} />
        ) : (
          <>
            <small>گزینه‌های این صفحه</small>
            <OptionList
              options={localOptions.filter((option) =>
                option.label.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())
              )}
              draft={draft}
              setDraft={setDraft}
            />
          </>
        )}
      </div>
      <footer>
        <button
          type="button"
          onClick={() => {
            onApply([]);
            close();
          }}
        >
          پاک کردن
        </button>
        <button
          className="is-primary"
          type="button"
          onClick={() => {
            onApply(draft);
            close();
          }}
        >
          اعمال {draft.length ? `(${draft.length.toLocaleString("fa-IR")})` : ""}
        </button>
      </footer>
    </>
  );
}

export function TableColumnFilter({
  field,
  title,
  options,
  selected,
  onApply,
  onSort,
}: {
  field: string;
  title: string;
  options: ColumnOption[] | (() => ColumnOption[]);
  selected: string[];
  onApply: (values: string[]) => void;
  onSort: (direction: "asc" | "desc") => void;
}) {
  const anchor = useRef<HTMLButtonElement>(null);
  return (
    <Popover className="table-column-filter">
      {({ close }) => (
        <>
          <PopoverButton
            ref={anchor}
            className={`main-table-heading${selected.length ? " is-filtered" : ""}`}
            aria-label={`فیلتر ستون ${title}`}
          >
            <span>{title}</span>
            <ChevronDown size={13} />
            {selected.length > 0 && <b>{selected.length.toLocaleString("fa-IR")}</b>}
          </PopoverButton>
          <PopoverPanel
            className="table-column-filter-panel"
            anchor={{ to: "bottom start", gap: 6, padding: 12 }}
            portal
            modal={false}
            dir="rtl"
            role="dialog"
            aria-label={`فیلتر ستون ${title}`}
          >
            <FilterBody
              field={field}
              options={options}
              selected={selected}
              onApply={onApply}
              onSort={onSort}
              close={close}
              anchor={anchor}
            />
          </PopoverPanel>
        </>
      )}
    </Popover>
  );
}
