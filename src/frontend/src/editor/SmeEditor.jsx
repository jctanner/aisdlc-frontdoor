import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { EditorView } from "@codemirror/view";
import { Button, Label } from "@patternfly/react-core";
import { MarkdownCodeEditor } from "./MarkdownCodeEditor";
import { extractHeadings } from "./markdownOutline";
import { appendReviewNote, formatReviewNote, locateQuote, parseReviewNotes, sectionForLine } from "./reviewNotes";

// Full-width alternative to the SME input form: the current strategy on the
// left (read-only), the Staff Engineer / SME input on the right. Saving and
// refining use the same workflow actions as the form view. Selecting text in
// the strategy adds a review note: the quote and comment are appended to the
// SME input (see reviewNotes.js), and the strategy highlights each quote.

const SME_SECTION = /^## Staff Engineer \/ SME Input[ \t]*$/m;

// Mirrors the backend's section bounds (`_save_strategy_sme_input`): the
// section runs from its heading to the next level-2 heading.
export function strategyWithoutSmeSection(markdown) {
  const source = String(markdown || "");
  const match = source.match(SME_SECTION);
  if (!match) return source;
  const bodyStart = match.index + match[0].length;
  const next = source.slice(bodyStart).search(/\n## /);
  const end = next < 0 ? source.length : bodyStart + next + 1;
  return `${(source.slice(0, match.index) + source.slice(end)).replace(/\n{3,}/g, "\n\n").trimEnd()}\n`;
}

const rejectAll = () => false;

export default function SmeEditor({ strategyKey, strategyMarkdown, draft, onDraftChange, savedInput, onSave, onRefine, canSave, canRefine, saving, refining, refineLabel, closedNote = "" }) {
  // closedNote: SME input can no longer change; both panes are read-only.
  const closed = Boolean(closedNote);
  const strategy = useMemo(() => strategyWithoutSmeSection(strategyMarkdown), [strategyMarkdown]);
  const headings = useMemo(() => extractHeadings(strategy), [strategy]);
  const strategyViewRef = useRef(null);
  const smeViewRef = useRef(null);
  const gridRef = useRef(null);
  const [selection, setSelection] = useState(null);
  const [noteTarget, setNoteTarget] = useState(null);
  const [noteBody, setNoteBody] = useState("");
  const notes = useMemo(() => parseReviewNotes(draft).map((note) => ({ ...note, range: locateQuote(strategy, note.quote) })), [draft, strategy]);
  const highlights = useMemo(() => notes.filter((note) => note.range).map((note) => ({ id: note.id, ...note.range })), [notes]);
  const unmatched = notes.filter((note) => !note.range).length;
  const [height, setHeight] = useState(null);
  const dirty = draft.trim() !== savedInput.trim();

  // Fill the viewport below the workspace tabs so each pane scrolls on its own.
  useLayoutEffect(() => {
    const measure = () => {
      if (!gridRef.current) return;
      const top = gridRef.current.getBoundingClientRect().top + window.scrollY;
      setHeight(Math.max(480, Math.floor(window.innerHeight - top - 24)));
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, []);

  const jumpToHeading = (heading) => {
    const view = strategyViewRef.current;
    if (!view) return;
    const line = view.state.doc.line(Math.min(heading.line + 1, view.state.doc.lines));
    view.dispatch({ effects: EditorView.scrollIntoView(line.from, { y: "start", yMargin: 8 }) });
  };

  const startNote = () => {
    if (!selection?.text.trim()) return;
    setNoteTarget({ quote: selection.text, section: sectionForLine(headings, selection.startLine - 1), startLine: selection.startLine, endLine: selection.endLine });
    setNoteBody("");
  };
  const cancelNote = () => { setNoteTarget(null); setNoteBody(""); };
  const addNote = () => {
    if (!noteTarget || !noteBody.trim()) return;
    onDraftChange(appendReviewNote(draft, formatReviewNote({ ...noteTarget, body: noteBody })));
    cancelNote();
    const strategyView = strategyViewRef.current;
    if (strategyView) strategyView.dispatch({ selection: { anchor: strategyView.state.selection.main.head } });
    // Let the SME pane receive the new text, then show the note.
    window.setTimeout(() => {
      const view = smeViewRef.current;
      if (view) view.dispatch({ effects: EditorView.scrollIntoView(view.state.doc.length, { y: "end", yMargin: 16 }) });
    }, 0);
  };
  const showNoteAt = (position) => {
    const note = notes.find((candidate) => candidate.range && position >= candidate.range.from && position <= candidate.range.to);
    const view = smeViewRef.current;
    if (!note || !view) return;
    const from = Math.min(note.from, view.state.doc.length);
    view.dispatch({ selection: { anchor: from, head: view.state.doc.lineAt(from).to }, effects: EditorView.scrollIntoView(from, { y: "start", yMargin: 16 }) });
  };

  const status = dirty ? "Unsaved changes" : savedInput.trim() ? "Saved" : "Not saved yet";
  return <div className="sme-editor">
    <div className="sme-editor-bar">
      <div className="sme-editor-identity"><strong>{strategyKey}</strong><span>Staff Engineer / SME input</span></div>
      <div className="sme-editor-actions">
        {closed ? <span className="sme-editor-closed">{closedNote}</span> : <>
        <Label color={dirty ? "orange" : savedInput.trim() ? "green" : "grey"}>{status}</Label>
        <Button variant="secondary" size="sm" onClick={onSave} isLoading={saving} isDisabled={!canSave || !dirty || !draft.trim()}>Save SME input</Button>
        <Button variant="primary" size="sm" onClick={onRefine} isLoading={refining} isDisabled={!canRefine || dirty}>{refineLabel}</Button></>}
      </div>
    </div>
    <div className="sme-editor-grid" ref={gridRef} style={height ? { height } : undefined}>
      <nav className="sme-editor-toc" aria-label="Strategy contents">
        <div className="sme-editor-pane-title"><strong>Contents</strong><span className="sme-editor-count">{headings.length}</span></div>
        <div className="sme-editor-toc-items">{headings.map((heading, index) => <button key={`${heading.id}-${index}`} type="button" className={`sme-editor-toc-item level-${heading.level}`} onClick={() => jumpToHeading(heading)}>{heading.number}. {heading.label}</button>)}</div>
      </nav>
      <section className="sme-editor-pane" aria-label="Current strategy">
        <div className="sme-editor-pane-title"><strong>Current strategy</strong><Label color="grey" isCompact>Read-only</Label>
          <span className="sme-editor-note-status">{notes.length > 0 && <span>{notes.length} review {notes.length === 1 ? "note" : "notes"}</span>}{unmatched > 0 && <Label color="orange" isCompact title="The quoted text no longer appears in the strategy, usually because refinement rewrote it.">{unmatched} not in current strategy</Label>}
            {closed ? null : selection?.text.trim() && !noteTarget ? <Button variant="primary" size="sm" onClick={startNote}>Add review note · lines {selection.startLine}–{selection.endLine}</Button> : !noteTarget && <span className="sme-editor-hint">Select text to add a review note</span>}</span></div>
        {noteTarget && <div className="sme-note-form">
          <div className="sme-note-target"><strong>Review note — {noteTarget.section || "Strategy"}</strong><span>lines {noteTarget.startLine}–{noteTarget.endLine}</span></div>
          <blockquote>{noteTarget.quote.trim()}</blockquote>
          <textarea aria-label="Review note" value={noteBody} onChange={(event) => setNoteBody(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) addNote(); if (event.key === "Escape") cancelNote(); }} placeholder="What should change here? The quote and this note are added to the SME input." autoFocus />
          <div className="sme-note-actions"><Button variant="primary" size="sm" onClick={addNote} isDisabled={!noteBody.trim()}>Add to SME input</Button><Button variant="link" size="sm" onClick={cancelNote}>Cancel</Button></div>
        </div>}
        <div className="sme-editor-surface"><MarkdownCodeEditor value={strategy} onChange={() => {}} externalViewRef={strategyViewRef} readOnly changeFilter={rejectAll} scrollInPane label="Current strategy (read-only)" onSelectionChange={setSelection} highlights={highlights} onPositionClick={showNoteAt} /></div>
      </section>
      <section className="sme-editor-pane" aria-label="SME input">
        <div className="sme-editor-pane-title"><strong>SME input</strong>{closed ? <Label color="grey" isCompact>Closed</Label> : <Label color="blue" isCompact>Editable</Label>}</div>
        <div className="sme-editor-surface"><MarkdownCodeEditor key={closed ? "closed" : "open"} value={draft} onChange={onDraftChange} externalViewRef={smeViewRef} readOnly={closed} changeFilter={closed ? rejectAll : null} scrollInPane label="SME input" placeholder="Constraints, architecture direction, component preferences, or risks the refined strategy must account for." /></div>
      </section>
    </div>
  </div>;
}
