import type { Editor } from "@tiptap/core";

/** Apply external content without resetting the selection on local edit echoes. */
export function syncEditorContent(editor: Editor, value: string) {
  if (editor.isDestroyed || editor.storage.utility.uploadInProgress || editor.getHTML() === value) return;

  // setContent replaces the document and maps its selection to the end. Capture
  // the existing range first, including selected text rather than only a caret.
  const { from, to } = editor.state.selection;
  editor.commands.setContent(value, false, { preserveWhitespace: true });
  const lastPosition = Math.max(1, editor.state.doc.content.size - 1);
  editor.commands.setTextSelection({
    from: Math.min(from, lastPosition),
    to: Math.min(to, lastPosition),
  });
}
