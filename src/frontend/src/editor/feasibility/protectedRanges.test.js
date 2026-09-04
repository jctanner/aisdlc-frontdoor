import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import { test } from "node:test";

const dom = new JSDOM("<!doctype html><html><body></body></html>");
globalThis.window = dom.window;
globalThis.document = dom.window.document;
Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
const { Editor } = await import("@tiptap/core");
const StarterKit = (await import("@tiptap/starter-kit")).default;
const { protectedContentPlugin } = await import("./protectedRanges.js");
const { logicalLineRanges } = await import("./blockIdentity.js");
const { mapAnnotationsThroughTransaction } = await import("./annotationAnchors.js");

function editorWithLock(lockedRanges) {
  const rejected = [];
  const editor = new Editor({
    extensions: [StarterKit, protectedContentPlugin({ lockedRanges, onReject: (reason) => rejected.push(reason) })],
    content: "<p>Business need is protected.</p><p>Users can edit this paragraph.</p>",
  });
  return { editor, rejected };
}

test("rejects a text insertion inside a locked range", () => {
  const { editor, rejected } = editorWithLock([{ from: 1, to: 23 }]);
  const before = editor.getJSON();
  editor.view.dispatch(editor.state.tr.insertText("X", 5));
  assert.deepEqual(editor.getJSON(), before);
  assert.equal(rejected.length, 1);
  editor.destroy();
});

test("rejects insertion exactly at a locked boundary", () => {
  const { editor, rejected } = editorWithLock([{ from: 1, to: 23 }]);
  editor.view.dispatch(editor.state.tr.insertText("X", 23));
  assert.equal(editor.getText(), "Business need is protected.\n\nUsers can edit this paragraph.");
  assert.equal(rejected.length, 1);
  editor.destroy();
});

test("rejects a structural deletion that removes a locked node", () => {
  const { editor, rejected } = editorWithLock([{ from: 0, to: 27 }]);
  editor.view.dispatch(editor.state.tr.delete(0, 27));
  assert.equal(editor.state.doc.childCount, 2);
  assert.equal(rejected.length, 1);
  editor.destroy();
});

test("allows edits outside the locked range", () => {
  const { editor, rejected } = editorWithLock([{ from: 1, to: 23 }]);
  editor.view.dispatch(editor.state.tr.insertText(" safely", 36));
  assert.match(editor.getText(), /Users .*safely.*can edit this paragraph/);
  assert.equal(rejected.length, 0);
  editor.destroy();
});

test("rejects a replacement that crosses a lock", () => {
  const { editor, rejected } = editorWithLock([{ from: 1, to: 23 }]);
  editor.view.dispatch(editor.state.tr.insertText("replacement", 5, 10));
  assert.match(editor.getText(), /^Business need is protected/);
  assert.equal(rejected.length, 1);
  editor.destroy();
});

test("calculates logical lines from hard breaks", () => {
  const editor = new Editor({ extensions: [StarterKit], content: "<p>one<br>two</p>" });
  const lines = logicalLineRanges(editor.state.doc);
  assert.equal(lines.length, 2);
  assert.ok(lines[0].to <= lines[1].from);
  editor.destroy();
});

test("maps an annotation and marks it stale when its content is deleted", () => {
  const { editor } = editorWithLock([]);
  const annotation = { id: "comment-1", anchor: { from: 1, to: 8 }, anchorState: "attached" };
  const transaction = editor.state.tr.delete(1, 8);
  const [mapped] = mapAnnotationsThroughTransaction([annotation], transaction);
  assert.equal(mapped.anchorState, "stale");
  editor.destroy();
});
