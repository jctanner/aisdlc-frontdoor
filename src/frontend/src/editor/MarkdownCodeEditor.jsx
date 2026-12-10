import { useEffect, useRef } from "react";
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { markdown } from "@codemirror/lang-markdown";
import { HighlightStyle, syntaxHighlighting, defaultHighlightStyle } from "@codemirror/language";
import { Annotation, EditorState, StateEffect, StateField, Transaction } from "@codemirror/state";
import { Decoration, EditorView, drawSelection, highlightActiveLine, keymap, lineNumbers, placeholder as placeholderText } from "@codemirror/view";
import { tags } from "@lezer/highlight";

// Shared CodeMirror Markdown source editor used by /test-editor and the
// feature workspace's full SME editor.

export const externalSync = Annotation.define();
const commentHighlightEffect = StateEffect.define();
const commentHighlightField = StateField.define({
  create: () => Decoration.none,
  update: (decorations, transaction) => {
    for (const effect of transaction.effects) if (effect.is(commentHighlightEffect)) return effect.value;
    return decorations.map(transaction.changes);
  },
  provide: (field) => EditorView.decorations.from(field),
});
const markdownHeadingHighlightStyle = HighlightStyle.define([
  { tag: tags.heading, color: "#7dd3fc", fontWeight: "700" },
  { tag: tags.heading1, color: "#67e8f9", fontWeight: "800" },
  { tag: tags.heading2, color: "#7dd3fc", fontWeight: "700" },
  { tag: tags.heading3, color: "#93c5fd", fontWeight: "700" },
  { tag: tags.heading4, color: "#a5b4fc", fontWeight: "700" },
  { tag: tags.heading5, color: "#c4b5fd", fontWeight: "700" },
  { tag: tags.heading6, color: "#ddd6fe", fontWeight: "700" },
  { tag: tags.strong, color: "#f8fafc", fontWeight: "800" },
  { tag: tags.emphasis, color: "#fde68a", fontStyle: "italic" },
]);

export function MarkdownCodeEditor({ value, onChange, externalViewRef, comments = [], lineOffset = 0, onSelectionChange, readOnly = false, changeFilter = null, scrollInPane = false, label = "Markdown source editor", placeholder = "", highlights = null, onPositionClick = null }) {
  // `highlights` ([{ id, from, to }] character ranges) replaces the line-based
  // `comments` decorations when given; `onPositionClick` receives the clicked
  // document position.
  const hostRef = useRef(null);
  const viewRef = useRef(null);
  const onChangeRef = useRef(onChange);
  const onSelectionChangeRef = useRef(onSelectionChange);
  onChangeRef.current = onChange;
  onSelectionChangeRef.current = onSelectionChange || (() => {});
  const onPositionClickRef = useRef(onPositionClick);
  onPositionClickRef.current = onPositionClick;

  useEffect(() => {
    if (!hostRef.current) return undefined;
    const state = EditorState.create({
      doc: value,
      extensions: [
        // Number lines in the full document's terms when this pane shows part of it.
        lineNumbers({ formatNumber: (number) => String(number + lineOffset) }), history(), drawSelection(), highlightActiveLine(), syntaxHighlighting(defaultHighlightStyle), syntaxHighlighting(markdownHeadingHighlightStyle), markdown(),
        commentHighlightField,
        ...(placeholder ? [placeholderText(placeholder)] : []),
        ...(readOnly ? [EditorView.editable.of(false)] : []),
        EditorState.transactionFilter.of((transaction) => transaction.docChanged && !transaction.annotation(externalSync) && changeFilter && !changeFilter(transaction) ? [] : transaction),
        keymap.of([...defaultKeymap, ...historyKeymap, indentWithTab]), EditorView.lineWrapping,
        EditorView.domEventHandlers({ click: (event, view) => { if (!onPositionClickRef.current || !view.state.selection.main.empty) return false; const pos = view.posAtCoords({ x: event.clientX, y: event.clientY }); if (pos != null) onPositionClickRef.current(pos); return false; } }),
        EditorView.updateListener.of((update) => {
          if (update.docChanged) onChangeRef.current(update.state.doc.toString());
          if (update.selectionSet) {
            const selection = update.state.selection.main;
            if (selection.empty) onSelectionChangeRef.current(null);
            else {
              const from = Math.min(selection.from, selection.to);
              const to = Math.max(selection.from, selection.to);
              onSelectionChangeRef.current({ from, to, startLine: update.state.doc.lineAt(from).number + lineOffset, endLine: update.state.doc.lineAt(to).number + lineOffset, text: update.state.doc.sliceString(from, to) });
            }
          }
        }),
        EditorView.theme({ "&": { fontSize: "13px" }, ".cm-scroller": { ...(scrollInPane ? {} : { overflow: "visible" }), fontFamily: '"Red Hat Mono", monospace' } }),
      ],
    });
    const view = new EditorView({ state, parent: hostRef.current });
    viewRef.current = view;
    if (externalViewRef) externalViewRef.current = view;
    return () => { view.destroy(); viewRef.current = null; if (externalViewRef) externalViewRef.current = null; };
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    if (view && view.state.doc.toString() !== value) view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value }, annotations: [externalSync.of(true), Transaction.addToHistory.of(false)] });
  }, [value]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    if (highlights) {
      const length = view.state.doc.length;
      const marks = highlights.filter((item) => item.from < item.to && item.to <= length).map((item) => Decoration.mark({ class: "cm-comment-highlight", attributes: { "data-note": item.id } }).range(item.from, item.to));
      view.dispatch({ effects: commentHighlightEffect.of(Decoration.set(marks, true)) });
      return;
    }
    const ranges = comments.flatMap((comment) => {
      const start = Math.max(1, Math.min(comment.startLine - lineOffset, view.state.doc.lines));
      const end = Math.max(start, Math.min(comment.endLine - lineOffset, view.state.doc.lines));
      return [Decoration.mark({ class: "cm-comment-highlight" }).range(view.state.doc.line(start).from, view.state.doc.line(end).to)];
    });
    view.dispatch({ effects: commentHighlightEffect.of(Decoration.set(ranges, true)) });
  }, [comments, lineOffset, highlights]);

  return <div className="markdown-code-editor" ref={hostRef} aria-label={label} />;
}
