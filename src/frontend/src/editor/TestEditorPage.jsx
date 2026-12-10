import { useEffect, useMemo, useRef, useState } from "react";
import { MarkdownCodeEditor } from "./MarkdownCodeEditor";
import { extractHeadings } from "./markdownOutline";
import { locateQuote } from "./reviewNotes";
import { Button, Card, CardBody, CardTitle, Label, PageSection } from "@patternfly/react-core";
import { splitFrontmatter, joinFrontmatter } from "./feasibility/markdownEnvelope";
import fixture from "./feasibility/fixture.md?raw";

const storageKey = "ai-sdlc.test-editor.document.v1";
const commentsStorageKey = "ai-sdlc.test-editor.comments.v1";

function loadDocument() {
  try {
    const saved = JSON.parse(window.localStorage.getItem(storageKey) || "null");
    if (saved?.content) return { ...saved, fromStorage: true };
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

export default function TestEditorPage({ onBack }) {
  const initial = useMemo(loadDocument, []);
  const initialMarkdown = useMemo(() => joinFrontmatter(initial.frontmatter, initial.content), [initial.frontmatter, initial.content]);
  const [savedMarkdown, setSavedMarkdown] = useState(initialMarkdown);
  const [markdown, setMarkdown] = useState(initialMarkdown);
  const [status, setStatus] = useState(initial.fromStorage ? "Saved locally" : "Fixture (not saved)");
  const [comments, setComments] = useState(loadComments);
  // Comments are saved with the document, by the Save button, not on every change.
  const [savedCommentsJson, setSavedCommentsJson] = useState(() => JSON.stringify(comments));
  const [selection, setSelection] = useState(null);
  const [editingCommentId, setEditingCommentId] = useState(null);
  const [commentDraft, setCommentDraft] = useState("");
  const [splitLayout, setSplitLayout] = useState(false);
  const [commentsOpen, setCommentsOpen] = useState(true);
  const editorViewRef = useRef(null);
  const immutableViewRef = useRef(null);
  const smeViewRef = useRef(null);
  const dirty = markdown !== savedMarkdown || JSON.stringify(comments) !== savedCommentsJson;
  const headings = useMemo(() => extractHeadings(markdown), [markdown]);
  const splitSource = useMemo(() => splitSmeSource(markdown), [markdown]);
  // A comment is anchored by its quoted text, not its stored line numbers, so
  // edits above it cannot move it onto other content. A comment whose quote is
  // no longer in the document is kept and shown as stale.
  const resolvedComments = useMemo(() => comments.map((comment) => {
    const range = locateQuote(markdown, comment.quote);
    if (!range) return { ...comment, stale: true };
    const startLine = markdown.slice(0, range.from).split("\n").length;
    const endLine = markdown.slice(0, range.to).split("\n").length;
    return { ...comment, startLine, endLine: Math.max(endLine, startLine + (comment.endLine - comment.startLine)), stale: false };
  }), [comments, markdown]);
  const attachedComments = useMemo(() => resolvedComments.filter((comment) => !comment.stale), [resolvedComments]);
  const immutableComments = useMemo(() => attachedComments.filter((comment) => comment.endLine < splitSource.smeStartLine), [attachedComments, splitSource.smeStartLine]);
  const smeComments = useMemo(() => attachedComments.filter((comment) => comment.startLine >= splitSource.smeStartLine), [attachedComments, splitSource.smeStartLine]);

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
    window.localStorage.setItem(commentsStorageKey, JSON.stringify(comments));
    setSavedMarkdown(markdown);
    setSavedCommentsJson(JSON.stringify(comments));
    setStatus("Saved locally");
  };

  const reset = () => {
    const { frontmatter, content } = splitFrontmatter(fixture);
    const resetMarkdown = joinFrontmatter(frontmatter, content);
    setMarkdown(resetMarkdown);
    window.localStorage.removeItem(storageKey);
    setSavedMarkdown(resetMarkdown);
    setComments([]);
    setSavedCommentsJson("[]");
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
  const cancelComment = (commentId) => {
    // A comment that was never given text is discarded rather than kept empty.
    setComments((current) => current.filter((comment) => comment.id !== commentId || comment.body.trim()));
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
      <div className="test-editor-controls"><Button variant="primary" size="sm" onClick={save} isDisabled={!dirty}>Save</Button><Button variant="secondary" size="sm" onClick={reset}>Reset</Button><label className="test-editor-layout-select"><select aria-label="Editor layout" value={splitLayout ? "split" : "single"} onChange={(event) => setSplitLayout(event.target.value === "split")}><option value="single">Single document</option><option value="split">Split SME input</option></select></label><Button variant="secondary" size="sm" aria-expanded={commentsOpen} onClick={() => setCommentsOpen((open) => !open)}>{commentsOpen ? "Hide" : "Show"} comments ({comments.length})</Button><Label color={dirty ? "orange" : "green"}>{dirty ? "Unsaved changes" : status}</Label></div>
    </div>
    <div className={`test-editor-workspace${splitLayout ? " is-split" : ""}${commentsOpen ? "" : " comments-closed"}`}>
      {!splitLayout && <>{toc}<main>
        <Card className="test-editor-card"><CardTitle><span>Markdown source</span><span className="test-editor-badges"><Label color="orange">Browser-local</Label><Label color="blue">SME input only</Label><Label color="grey">Syntax highlighted</Label></span></CardTitle><CardBody>
          <div className="test-editor-surface"><MarkdownCodeEditor value={markdown} onChange={(next) => { setMarkdown(next); setStatus("Unsaved changes"); }} externalViewRef={editorViewRef} comments={attachedComments} onSelectionChange={setSelection} changeFilter={changeIsInsideSmeRange} /></div>
        </CardBody></Card>
      </main></>}
      {splitLayout && <><div className="test-editor-split-reference">{toc}<main className="test-editor-split-pane">
        <Card className="test-editor-card"><CardTitle><span>Immutable Markdown</span><Label color="grey">Read-only</Label></CardTitle><CardBody><div className="test-editor-surface"><MarkdownCodeEditor value={splitSource.immutable} onChange={() => {}} externalViewRef={immutableViewRef} comments={immutableComments} onSelectionChange={setSelection} readOnly changeFilter={changeIsInsideSmeRange} /></div></CardBody></Card>
      </main></div><main className="test-editor-split-pane">
        <Card className="test-editor-card"><CardTitle><span>SME input</span><Label color="blue">Editable</Label></CardTitle><CardBody><div className="test-editor-surface"><MarkdownCodeEditor value={splitSource.sme} onChange={(next) => { setMarkdown(splitSource.immutable + next); setStatus("Unsaved changes"); }} externalViewRef={smeViewRef} comments={smeComments} lineOffset={splitSource.smeStartLine - 1} onSelectionChange={setSelection} changeFilter={changeIsInsideSmeRange} /></div></CardBody></Card>
      </main></>}
      <aside className={`test-editor-sidebar test-editor-comments${splitLayout ? " split-comments" : ""}${commentsOpen ? " is-open" : ""}`} aria-label="Comments">
        <div className="test-editor-sidebar-heading"><strong>Comments</strong><div><span>{comments.length}</span><Button variant="plain" size="sm" aria-label="Close comments drawer" onClick={() => setCommentsOpen(false)}>×</Button></div></div>
        {selection && <div className="test-editor-selection"><strong>Lines {selection.startLine}–{selection.endLine} selected</strong><Button variant="primary" size="sm" onClick={addComment}>Add comment</Button></div>}
        {comments.length === 0 && !selection && <div className="test-editor-empty"><strong>No comments yet</strong><p>Select one or more lines to leave a review comment.</p></div>}
        <div className="test-editor-comment-list">{resolvedComments.map((comment) => <article className={`test-editor-comment${comment.stale ? " is-stale" : ""}`} key={comment.id} tabIndex={comment.stale ? -1 : 0} aria-label={comment.stale ? "Comment whose text is no longer in the document" : `Comment on lines ${comment.startLine}–${comment.endLine}; press Enter to show it`}
          onClick={(event) => { if (!comment.stale && !event.target.closest("button, textarea, a, input")) focusComment(comment); }}
          onKeyDown={(event) => { if (!comment.stale && event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); focusComment(comment); } }}>
          <div className="test-editor-comment-meta"><strong>{comment.stale ? "Not found in the document" : `Lines ${comment.startLine}–${comment.endLine}`}</strong><button type="button" onClick={() => deleteComment(comment.id)}>Delete</button></div>
          <blockquote>{comment.quote || "Selected lines"}</blockquote>
          {editingCommentId === comment.id ? <div className="test-editor-comment-form"><textarea aria-label="Comment text" value={commentDraft} onChange={(event) => setCommentDraft(event.target.value)} autoFocus /><div><Button variant="primary" size="sm" onClick={() => saveComment(comment.id)} isDisabled={!commentDraft.trim()}>Save</Button><Button variant="link" size="sm" onClick={() => cancelComment(comment.id)}>Cancel</Button></div></div> : <><p>{comment.body}</p><Button variant="link" size="sm" onClick={() => beginEditComment(comment)}>Edit</Button></>}
        </article>)}</div>
      </aside>
    </div>
  </PageSection>;
}
