import { useEffect, useRef, useState } from "react";
import { ChevronDown, Pencil, Plus, Trash2 } from "lucide-react";
import { browserId } from "../browser-id";
import { persianDate } from "../utils";

export interface DashboardNote {
  id: string;
  text: string;
  created_at?: string;
  updated_at?: string;
}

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
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const busy = useRef(false);
  const input = useRef<HTMLTextAreaElement>(null);
  // Background dashboard refreshes must not overwrite an unfinished edit.
  useEffect(() => {
    if (open && editingId) input.current?.focus();
  }, [open, editingId]);

  const closeEditor = () => {
    setOpen(false);
    setEditingId(null);
    setDraft("");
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
              <details>
                <summary>
                  <span className="crm-truncate" data-overflow-text={note.text}>
                    {note.text}
                  </span>
                  <ChevronDown size={14} aria-hidden="true" />
                </summary>
                <p className="dashboard-note-text">{note.text}</p>
              </details>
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
            if (!text || saving) return;
            if (editingId && !notes.some((note) => note.id === editingId)) {
              setEditingId(null);
              setError("این یادداشت دیگر وجود ندارد. متن حفظ شده است؛ برای ثبت یادداشت جدید، دوباره ذخیره کنید.");
              return;
            }
            const now = new Date().toISOString();
            const next = editingId
              ? notes.map((note) => (note.id === editingId ? { ...note, text, updated_at: now } : note))
              : [{ id: browserId(), text, created_at: now, updated_at: now }, ...notes];
            void persist(next, closeEditor);
          }}
        >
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
                Boolean(editingId && notes.find((note) => note.id === editingId)?.text === draft.trim())
              }
            >
              {saving ? "در حال ذخیره…" : "ذخیره یادداشت"}
            </button>
          </div>
        </form>
      )}
      {error && (
        <p className="dashboard-note-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
