import { useEffect, useMemo, useRef, useState } from "react";
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { markdown } from "@codemirror/lang-markdown";
import { HighlightStyle, syntaxHighlighting, defaultHighlightStyle } from "@codemirror/language";
import { Annotation, EditorState, StateEffect, StateField } from "@codemirror/state";
import { Decoration, EditorView, drawSelection, highlightActiveLine, keymap, lineNumbers } from "@codemirror/view";
import { tags } from "@lezer/highlight";
import { Button, Card, CardBody, CardTitle, Label, PageSection } from "@patternfly/react-core";
import { splitFrontmatter, joinFrontmatter } from "./feasibility/markdownEnvelope";
import fixture from "./feasibility/fixture.md?raw";

const storageKey = "ai-sdlc.test-editor.document.v1";
const commentsStorageKey = "ai-sdlc.test-editor.comments.v1";
const externalSync = Annotation.define();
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

function loadDocument() {
  try {
    const saved = JSON.parse(window.localStorage.getItem(storageKey) || "null");
    if (saved?.content) return saved;
  } catch (_) {
    // Browser-local state is disposable; fall back to the checked-in fixture.
  }
  const { frontmatter, content } = splitFrontmatter(fixture);
  return { frontmatter, content };
}

function loadComments() {
  try {
    const saved = JSON.parse(window.localStorage.getItem(commentsStorageKey) || "[]");
    return Array.isArray(saved) ? saved : [];
  } catch (_) {
    return [];
  }
}

function extractHeadings(source) {
  const counts = new Map();
  const numbering = [];
  let rootLevel = null;
  return String(source).split(/\r?\n/).flatMap((text, line) => {
    const match = text.match(/^(#{1,6})\s+(.+?)\s*$/);
    if (!match) return [];
    const level = match[1].length;
    if (rootLevel === null) rootLevel = level;
    numbering[level] = (numbering[level] || 0) + 1;
    numbering.fill(0, level + 1);
    const label = match[2].replace(/[`*_~]/g, "").trim();
    const base = label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `heading-${line + 1}`;
    const count = counts.get(base) || 0;
    counts.set(base, count + 1);
    const number = numbering.slice(rootLevel, level + 1).filter(Boolean).join(".");
    return [{ label, level, line, number, id: count ? `${base}-${count + 1}` : base }];
  });
}

function editableSmeRange(state) {
  for (let lineNumber = 1; lineNumber <= state.doc.lines; lineNumber += 1) {
    const line = state.doc.line(lineNumber);
    if (/^## Staff Engineer \/ SME Input\s*$/.test(line.text)) {
      return { from: Math.min(line.to + 1, state.doc.length), to: state.doc.length };
    }
  }
  return null;
}

function changeIsInsideSmeRange(transaction) {
  if (transaction.annotation(externalSync)) return true;
  const range = editableSmeRange(transaction.startState);
  if (!range) return false;
  let allowed = true;
  transaction.changes.iterChanges((from, to) => {
    if (from < range.from || to > range.to || (from === to && from > range.to)) allowed = false;
  });
  return allowed;
}

function splitSmeSource(source) {
  const match = String(source).match(/^## Staff Engineer \/ SME Input\s*$/m);
  if (!match) return { immutable: String(source), sme: "", smeStartLine: 1 };
  const start = match.index;
  return { immutable: source.slice(0, start), sme: source.slice(start), smeStartLine: source.slice(0, start).split(/\r?\n/).length };
}

function MarkdownCodeEditor({ value, onChange, externalViewRef, comments, lineOffset = 0, onSelectionChange, readOnly = false }) {
  const hostRef = useRef(null);
  const viewRef = useRef(null);
  const onChangeRef = useRef(onChange);
  const onSelectionChangeRef = useRef(onSelectionChange);
  onChangeRef.current = onChange;
  onSelectionChangeRef.current = onSelectionChange;

  useEffect(() => {
    if (!hostRef.current) return undefined;
    const state = EditorState.create({
      doc: value,
      extensions: [
        lineNumbers(), history(), drawSelection(), highlightActiveLine(), syntaxHighlighting(defaultHighlightStyle), syntaxHighlighting(markdownHeadingHighlightStyle), markdown(),
        commentHighlightField,
        ...(readOnly ? [EditorView.editable.of(false)] : []),
        EditorState.transactionFilter.of((transaction) => transaction.docChanged && !changeIsInsideSmeRange(transaction) ? [] : transaction),
        keymap.of([...defaultKeymap, ...historyKeymap, indentWithTab]), EditorView.lineWrapping,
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
        EditorView.theme({ "&": { fontSize: "13px" }, ".cm-scroller": { overflow: "visible", fontFamily: '"Red Hat Mono", monospace' } }),
      ],
    });
    const view = new EditorView({ state, parent: hostRef.current });
    viewRef.current = view;
    if (externalViewRef) externalViewRef.current = view;
    return () => { view.destroy(); viewRef.current = null; if (externalViewRef) externalViewRef.current = null; };
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    if (view && view.state.doc.toString() !== value) view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value }, annotations: externalSync.of(true) });
  }, [value]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    const ranges = comments.flatMap((comment) => {
      const start = Math.max(1, Math.min(comment.startLine - lineOffset, view.state.doc.lines));
      const end = Math.max(start, Math.min(comment.endLine - lineOffset, view.state.doc.lines));
      return [Decoration.mark({ class: "cm-comment-highlight" }).range(view.state.doc.line(start).from, view.state.doc.line(end).to)];
    });
    view.dispatch({ effects: commentHighlightEffect.of(Decoration.set(ranges, true)) });
  }, [comments, lineOffset]);

  return <div className="markdown-code-editor" ref={hostRef} aria-label="Markdown source editor" />;
}

export default function TestEditorPage({ onBack }) {
  const initial = useMemo(loadDocument, []);
  const initialMarkdown = useMemo(() => joinFrontmatter(initial.frontmatter, initial.content), [initial.frontmatter, initial.content]);
  const [savedMarkdown, setSavedMarkdown] = useState(initialMarkdown);
  const [markdown, setMarkdown] = useState(initialMarkdown);
  const [status, setStatus] = useState("Saved locally");
  const [comments, setComments] = useState(loadComments);
  const [selection, setSelection] = useState(null);
  const [editingCommentId, setEditingCommentId] = useState(null);
  const [commentDraft, setCommentDraft] = useState("");
  const [splitLayout, setSplitLayout] = useState(false);
  const [commentsOpen, setCommentsOpen] = useState(true);
  const editorViewRef = useRef(null);
  const immutableViewRef = useRef(null);
  const smeViewRef = useRef(null);
  const dirty = markdown !== savedMarkdown;
  const headings = useMemo(() => extractHeadings(markdown), [markdown]);
  const splitSource = useMemo(() => splitSmeSource(markdown), [markdown]);
  const immutableComments = useMemo(() => comments.filter((comment) => comment.endLine < splitSource.smeStartLine), [comments, splitSource.smeStartLine]);
  const smeComments = useMemo(() => comments.filter((comment) => comment.startLine >= splitSource.smeStartLine), [comments, splitSource.smeStartLine]);

  useEffect(() => {
    window.localStorage.setItem(commentsStorageKey, JSON.stringify(comments));
  }, [comments]);

  useEffect(() => {
    setCommentsOpen(!splitLayout);
  }, [splitLayout]);

  const jumpToHeading = (heading) => {
    const inSme = splitLayout && heading.line + 1 >= splitSource.smeStartLine;
    const view = inSme ? smeViewRef.current : (splitLayout ? immutableViewRef.current : editorViewRef.current);
    if (!view) return;
    const localLine = inSme ? heading.line + 1 - (splitSource.smeStartLine - 1) : heading.line + 1;
    const line = view.state.doc.line(Math.max(1, Math.min(localLine, view.state.doc.lines)));
    view.dispatch({ selection: { anchor: line.from } });
    view.focus();
    const coords = view.coordsAtPos(line.from);
    if (coords) {
      const scrollTarget = splitLayout ? view.scrollDOM : document.querySelector(".test-editor-page");
      if (scrollTarget) {
        const targetRect = scrollTarget.getBoundingClientRect();
        scrollTarget.scrollTo({ top: Math.max(0, scrollTarget.scrollTop + coords.top - targetRect.top - 80), behavior: "smooth" });
      }
    }
  };

  const focusComment = (comment) => {
    const inSme = splitLayout && comment.startLine >= splitSource.smeStartLine;
    const view = inSme ? smeViewRef.current : (splitLayout ? immutableViewRef.current : editorViewRef.current);
    if (!view) return;
    const lineOffset = inSme ? splitSource.smeStartLine - 1 : 0;
    const start = view.state.doc.line(Math.max(1, Math.min(comment.startLine - lineOffset, view.state.doc.lines)));
    const end = view.state.doc.line(Math.max(start.number, Math.min(comment.endLine - lineOffset, view.state.doc.lines)));
    view.dispatch({ selection: { anchor: start.from, head: end.to } });
    view.focus();
    const coords = view.coordsAtPos(start.from);
    if (coords) {
      const scrollTarget = splitLayout ? view.scrollDOM : document.querySelector(".test-editor-page");
      if (scrollTarget) {
        const targetRect = scrollTarget.getBoundingClientRect();
        scrollTarget.scrollTo({ top: Math.max(0, scrollTarget.scrollTop + coords.top - targetRect.top - 80), behavior: "smooth" });
      }
    }
  };

  const save = () => {
    const { frontmatter, content } = splitFrontmatter(markdown);
    window.localStorage.setItem(storageKey, JSON.stringify({ version: 1, frontmatter, content, savedAt: new Date().toISOString() }));
    setSavedMarkdown(markdown);
    setStatus("Saved locally");
  };

  const reset = () => {
    const { frontmatter, content } = splitFrontmatter(fixture);
    const resetMarkdown = joinFrontmatter(frontmatter, content);
    setMarkdown(resetMarkdown);
    window.localStorage.removeItem(storageKey);
    setSavedMarkdown(resetMarkdown);
    setComments([]);
    setSelection(null);
    setEditingCommentId(null);
    setCommentDraft("");
    window.localStorage.removeItem(commentsStorageKey);
    setStatus("Reset to fixture");
  };

  const addComment = () => {
    if (!selection) return;
    const comment = { id: `comment-${Date.now()}`, startLine: selection.startLine, endLine: selection.endLine, quote: selection.text.trim().slice(0, 240), body: "", createdAt: new Date().toISOString() };
    setComments((current) => [...current, comment]);
    setEditingCommentId(comment.id);
    setCommentDraft("");
  };

  const beginEditComment = (comment) => { setEditingCommentId(comment.id); setCommentDraft(comment.body); };
  const saveComment = (commentId) => {
    if (!commentDraft.trim()) return;
    setComments((current) => current.map((comment) => comment.id === commentId ? { ...comment, body: commentDraft.trim() } : comment));
    setEditingCommentId(null);
    setCommentDraft("");
  };
  const deleteComment = (commentId) => {
    setComments((current) => current.filter((comment) => comment.id !== commentId));
    if (editingCommentId === commentId) { setEditingCommentId(null); setCommentDraft(""); }
  };

  const toc = <aside className="test-editor-sidebar test-editor-toc" aria-label="Table of contents">
    <div className="test-editor-sidebar-heading"><strong>Contents</strong><span>{headings.length}</span></div>
    <nav>{headings.map((heading, index) => <button key={`${heading.id}-${index}`} type="button" className={`test-editor-toc-item level-${heading.level}`} onClick={() => jumpToHeading(heading)}>{heading.number}. {heading.label}</button>)}</nav>
  </aside>;

  return <PageSection className="test-editor-page">
    <div className="test-editor-control-bar">
      <div className="test-editor-document-identity"><Button variant="link" size="sm" onClick={onBack}>← Features</Button><span className="test-editor-control-divider" /><strong>RHAISTRAT-2.md</strong><Label color="blue">Local</Label></div>
      <div className="test-editor-controls"><Button variant="primary" size="sm" onClick={save} isDisabled={!dirty}>Save</Button><Button variant="secondary" size="sm" onClick={reset}>Reset</Button><label className="test-editor-layout-select"><select aria-label="Editor layout" value={splitLayout ? "split" : "single"} onChange={(event) => setSplitLayout(event.target.value === "split")}><option value="single">Single document</option><option value="split">Split SME input</option></select></label><Button variant="secondary" size="sm" aria-expanded={commentsOpen} onClick={() => setCommentsOpen((open) => !open)}>{commentsOpen ? "Hide" : "Show"} comments ({comments.length})</Button><Label color={dirty ? "orange" : "green"}>{status}</Label></div>
    </div>
    <div className={`test-editor-workspace${splitLayout ? " is-split" : ""}${commentsOpen ? "" : " comments-closed"}`}>
      {!splitLayout && <>{toc}<main>
        <Card className="test-editor-card"><CardTitle><span>Markdown source</span><span className="test-editor-badges"><Label color="orange">Browser-local</Label><Label color="blue">SME input only</Label><Label color="grey">Syntax highlighted</Label></span></CardTitle><CardBody>
          <div className="test-editor-surface"><MarkdownCodeEditor value={markdown} onChange={(next) => { setMarkdown(next); setStatus("Unsaved changes"); }} externalViewRef={editorViewRef} comments={comments} onSelectionChange={setSelection} /></div>
        </CardBody></Card>
      </main></>}
      {splitLayout && <><div className="test-editor-split-reference">{toc}<main className="test-editor-split-pane">
        <Card className="test-editor-card"><CardTitle><span>Immutable Markdown</span><Label color="grey">Read-only</Label></CardTitle><CardBody><div className="test-editor-surface"><MarkdownCodeEditor value={splitSource.immutable} onChange={() => {}} externalViewRef={immutableViewRef} comments={immutableComments} readOnly /></div></CardBody></Card>
      </main></div><main className="test-editor-split-pane">
        <Card className="test-editor-card"><CardTitle><span>SME input</span><Label color="blue">Editable</Label></CardTitle><CardBody><div className="test-editor-surface"><MarkdownCodeEditor value={splitSource.sme} onChange={(next) => { setMarkdown(splitSource.immutable + next); setStatus("Unsaved changes"); }} externalViewRef={smeViewRef} comments={smeComments} lineOffset={splitSource.smeStartLine - 1} onSelectionChange={setSelection} /></div></CardBody></Card>
      </main></>}
      <aside className={`test-editor-sidebar test-editor-comments${splitLayout ? " split-comments" : ""}${commentsOpen ? " is-open" : ""}`} aria-label="Comments">
        <div className="test-editor-sidebar-heading"><strong>Comments</strong><div><span>{comments.length}</span><Button variant="plain" size="sm" aria-label="Close comments drawer" onClick={() => setCommentsOpen(false)}>×</Button></div></div>
        {selection && <div className="test-editor-selection"><strong>Lines {selection.startLine}–{selection.endLine} selected</strong><Button variant="primary" size="sm" onClick={addComment}>Add comment</Button></div>}
        {comments.length === 0 && !selection && <div className="test-editor-empty"><strong>No comments yet</strong><p>Select one or more lines to leave a review comment.</p></div>}
        <div className="test-editor-comment-list">{comments.map((comment) => <article className="test-editor-comment" key={comment.id} onClick={() => focusComment(comment)}>
          <div className="test-editor-comment-meta"><strong>Lines {comment.startLine}–{comment.endLine}</strong><button type="button" onClick={() => deleteComment(comment.id)}>Delete</button></div>
          <blockquote>{comment.quote || "Selected lines"}</blockquote>
          {editingCommentId === comment.id ? <div className="test-editor-comment-form"><textarea aria-label="Comment text" value={commentDraft} onChange={(event) => setCommentDraft(event.target.value)} autoFocus /><div><Button variant="primary" size="sm" onClick={() => saveComment(comment.id)} isDisabled={!commentDraft.trim()}>Save</Button><Button variant="link" size="sm" onClick={() => { setEditingCommentId(null); setCommentDraft(""); }}>Cancel</Button></div></div> : <><p>{comment.body}</p><Button variant="link" size="sm" onClick={() => beginEditComment(comment)}>Edit</Button></>}
        </article>)}</div>
      </aside>
    </div>
  </PageSection>;
}
