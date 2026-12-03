import assert from "node:assert/strict";
import { describe, it, mock } from "node:test";
import { syncEditorContent } from "../src/helpers/sync-content.ts";

function editorAt(from: number, to = from) {
  const state = { selection: { from, to }, doc: { content: { size: 202 } } };
  const editor = {
    isDestroyed: false,
    storage: { utility: { uploadInProgress: false } },
    getHTML: () => "<p>Current text</p>",
    state,
    commands: {
      setContent: mock.fn(() => {
        // Document replacement moves the selection, as it does in Tiptap.
        state.selection = { from: 201, to: 201 };
      }),
      setTextSelection: mock.fn(),
    },
  };
  return {
    editor,
    sync: (value: string) => syncEditorContent(editor as unknown as Parameters<typeof syncEditorContent>[0], value),
  };
}

describe("controlled description editor selection", () => {
  it("leaves local edit echoes untouched, preserving the caret, selection and undo history", () => {
    const { editor, sync } = editorAt(17, 26);
    sync(editor.getHTML());
    assert.equal(editor.commands.setContent.mock.callCount(), 0);
    assert.equal(editor.commands.setTextSelection.mock.callCount(), 0);
    assert.deepEqual(editor.state.selection, { from: 17, to: 26 });
  });

  it("keeps the original middle caret when different external content arrives", () => {
    const { editor, sync } = editorAt(17);
    sync("<p>External text</p>");
    assert.deepEqual(editor.commands.setContent.mock.calls[0].arguments, [
      "<p>External text</p>",
      false,
      {
        preserveWhitespace: true,
      },
    ]);
    assert.deepEqual(editor.commands.setTextSelection.mock.calls[0].arguments, [{ from: 17, to: 17 }]);
  });

  it("preserves a selected range instead of collapsing it to the end", () => {
    const { editor, sync } = editorAt(17, 26);
    sync("<p>External text</p>");
    assert.deepEqual(editor.commands.setTextSelection.mock.calls[0].arguments, [{ from: 17, to: 26 }]);
  });

  it("clamps the selection when a form reset supplies a shorter or empty document", () => {
    for (const size of [2, 12]) {
      const { editor, sync } = editorAt(17, 26);
      editor.commands.setContent.mock.mockImplementation(() => {
        editor.state.doc.content.size = size;
      });
      sync("<p></p>");
      assert.deepEqual(editor.commands.setTextSelection.mock.calls[0].arguments, [{ from: size - 1, to: size - 1 }]);
    }
  });

  it("does not replace content during uploads or after the editor is destroyed", () => {
    for (const property of ["uploading", "destroyed"]) {
      const { editor, sync } = editorAt(17);
      editor.isDestroyed = property === "destroyed";
      editor.storage.utility.uploadInProgress = property === "uploading";
      sync("<p>External text</p>");
      assert.equal(editor.commands.setContent.mock.callCount(), 0);
    }
  });
});
