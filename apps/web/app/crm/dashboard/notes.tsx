import { useEffect, useRef, useState } from "react";
import { Pencil, Plus, Trash2, X } from "lucide-react";
import { DialogTitle } from "@headlessui/react";
import { ModalCore } from "@plane/ui";
import { browserId } from "../browser-id";
import { persianDate } from "../utils";

export interface DashboardNote {
  id: string;
  text: string;
  title?: string;
  created_at?: string;
  updated_at?: string;
}

export const noteTitle = (note: DashboardNote) =>
  (typeof note.title === "string" && note.title.trim()) || note.text.trim().split(/\r?\n/)[0].slice(0, 100);

/** An explicit empty list also means the legacy note was intentionally deleted. */
export function dashboardNotes(config: Record<string, unknown>): DashboardNote[] {
  if (Array.isArray(config.notes)) {
    return config.notes.filter((note): note is DashboardNote =>
      Boolean(note && typeof note.id === "string" && typeof note.text === "string" && note.text.trim())
    );
  }
  return typeof config.text === "string" && config.text.trim() ? [{ id: "legacy-note", text: config.text }] : [];
}

export function NoteWidget({
  notes,
  onSave,
}: {
  notes: DashboardNote[];
  onSave?: (notes: DashboardNote[]) => Promise<void>;
}) {
  const [open, setOpen] = useState(!notes.length);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [title, setTitle] = useState("");
  const [readingId, setReadingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const busy = useRef(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const reading = notes.find((note) => note.id === readingId);
  const editing = notes.find((note) => note.id === editingId);
  // Background dashboard refreshes must not overwrite an unfinished edit.
  useEffect(() => {
    if (open && editingId) input.current?.focus();
  }, [open, editingId]);

  const closeEditor = () => {
    setOpen(false);
    setEditingId(null);
    setDraft("");
    setTitle("");
  };
  async function persist(next: DashboardNote[], done: () => void) {
    if (!onSave || busy.current) return;
    busy.current = true;
    setSaving(true);
    setError("");
    try {
      await onSave(next);
      done();
    } catch {
      setError("ذخیره تغییرات یادداشت انجام نشد. دوباره تلاش کنید.");
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }
  return (
    <section className="dashboard-notes" aria-label="یادداشت‌های شخصی" aria-busy={saving}>
      <div className="dashboard-notes-toolbar">
        <span>{notes.length.toLocaleString("fa-IR")} یادداشت</span>
        {onSave && (
          <button
            type="button"
            className="dashboard-note-new"
            disabled={saving}
            onClick={() => {
              setEditingId(null);
              setDraft("");
              setTitle("");
              setOpen(true);
              setError("");
              setDeletingId(null);
              window.requestAnimationFrame(() => input.current?.focus());
            }}
          >
            <Plus size={14} aria-hidden="true" /> یادداشت جدید
          </button>
        )}
      </div>
      {!notes.length && <p className="dashboard-notes-empty">هنوز یادداشتی ثبت نشده است.</p>}
      {notes.length > 0 && (
        <ol className="dashboard-notes-list" aria-label="یادداشت‌های ذخیره‌شده">
          {notes.map((note) => (
            <li key={note.id} className={note.id === editingId ? "is-editing" : undefined}>
              <button type="button" className="dashboard-note-topic" onClick={() => setReadingId(note.id)}>
                <span className="crm-truncate" data-overflow-text={noteTitle(note)}>
                  {noteTitle(note)}
                </span>
              </button>
              <div className="dashboard-note-meta">
                <span>
                  {note.updated_at && (
                    <time dateTime={note.updated_at}>
                      {persianDate(note.updated_at, { year: "numeric", hour: "2-digit", minute: "2-digit" })}
                    </time>
                  )}
                </span>
                {onSave && (
                  <div className="dashboard-note-actions">
                    <button
                      type="button"
                      aria-label="ویرایش یادداشت"
                      disabled={saving}
                      onClick={() => {
                        setEditingId(note.id);
                        setDraft(note.text);
                        setTitle(noteTitle(note));
                        setOpen(true);
                        setDeletingId(null);
                        setError("");
                      }}
                    >
                      <Pencil size={14} aria-hidden="true" /> ویرایش
                    </button>
                    <button
                      type="button"
                      aria-label="حذف یادداشت"
                      disabled={saving}
                      onClick={() => {
                        setDeletingId(note.id);
                        setError("");
                      }}
                    >
                      <Trash2 size={14} aria-hidden="true" /> حذف
                    </button>
                  </div>
                )}
              </div>
              {onSave && deletingId === note.id && (
                <div className="dashboard-note-delete" role="group" aria-label="تأیید حذف یادداشت">
                  <span>این یادداشت حذف شود؟</span>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() =>
                      void persist(
                        notes.filter((item) => item.id !== note.id),
                        () => {
                          setDeletingId(null);
                          if (editingId === note.id) closeEditor();
                          if (readingId === note.id) setReadingId(null);
                        }
                      )
                    }
                  >
                    حذف شود
                  </button>
                  <button type="button" disabled={saving} onClick={() => setDeletingId(null)}>
                    انصراف
                  </button>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      {onSave && open && (
        <form
          className="dashboard-note-editor"
          onSubmit={(event) => {
            event.preventDefault();
            const text = draft.trim();
            const topic = title.trim();
            if (!text || !topic || saving) return;
            if (editingId && !notes.some((note) => note.id === editingId)) {
              setEditingId(null);
              setError("این یادداشت دیگر وجود ندارد. متن حفظ شده است؛ برای ثبت یادداشت جدید، دوباره ذخیره کنید.");
              return;
            }
            const now = new Date().toISOString();
            const next = editingId
              ? notes.map((note) => (note.id === editingId ? { ...note, title: topic, text, updated_at: now } : note))
              : [{ id: browserId(), title: topic, text, created_at: now, updated_at: now }, ...notes];
            void persist(next, closeEditor);
          }}
        >
          <label>
            عنوان یادداشت
            <input
              aria-label="عنوان یادداشت"
              value={title}
              maxLength={160}
              required
              disabled={saving}
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <label>
            {editingId ? "ویرایش یادداشت" : "یادداشت جدید"}
            <textarea
              ref={input}
              aria-label="یادداشت شخصی"
              placeholder="یادداشت خود را اینجا بنویسید…"
              value={draft}
              maxLength={10000}
              disabled={saving}
              onChange={(event) => setDraft(event.target.value)}
            />
          </label>
          <div className="dashboard-note-editor-actions">
            <button type="button" className="dashboard-note-cancel" disabled={saving} onClick={closeEditor}>
              انصراف
            </button>
            <button
              type="submit"
              className="dashboard-note-save"
              disabled={
                saving ||
                !draft.trim() ||
                !title.trim() ||
                Boolean(editing && editing.text === draft.trim() && noteTitle(editing) === title.trim())
              }
            >
              {saving ? "در حال ذخیره…" : "ذخیره یادداشت"}
            </button>
          </div>
        </form>
      )}
      {reading && (
        <ModalCore
          isOpen
          handleClose={() => setReadingId(null)}
          className="create-modal dashboard-note-dialog"
          dialogClassName="dashboard-note-dialog-layer"
        >
          <header>
            <DialogTitle as="h2">{noteTitle(reading)}</DialogTitle>
            <button type="button" aria-label="بستن یادداشت" onClick={() => setReadingId(null)}>
              <X size={18} aria-hidden="true" />
            </button>
          </header>
          <p className="dashboard-note-text">{reading.text}</p>
        </ModalCore>
      )}
      {error && (
        <p className="dashboard-note-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
