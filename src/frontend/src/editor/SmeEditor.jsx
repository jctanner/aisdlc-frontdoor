import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { EditorView } from "@codemirror/view";
import { Button, Label } from "@patternfly/react-core";
import { MarkdownCodeEditor } from "./MarkdownCodeEditor";
import { extractHeadings } from "./markdownOutline";

// Full-width alternative to the SME input form: the current strategy on the
// left (read-only), the Staff Engineer / SME input on the right. Saving and
// refining use the same workflow actions as the form view.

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

export default function SmeEditor({ strategyKey, strategyMarkdown, draft, onDraftChange, savedInput, onSave, onRefine, canSave, canRefine, saving, refining, refineLabel }) {
  const strategy = useMemo(() => strategyWithoutSmeSection(strategyMarkdown), [strategyMarkdown]);
  const headings = useMemo(() => extractHeadings(strategy), [strategy]);
  const strategyViewRef = useRef(null);
  const gridRef = useRef(null);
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

  const status = dirty ? "Unsaved changes" : savedInput.trim() ? "Saved" : "Not saved yet";
  return <div className="sme-editor">
    <div className="sme-editor-bar">
      <div className="sme-editor-identity"><strong>{strategyKey}</strong><span>Staff Engineer / SME input</span></div>
      <div className="sme-editor-actions">
        <Label color={dirty ? "orange" : savedInput.trim() ? "green" : "grey"}>{status}</Label>
        <Button variant="secondary" size="sm" onClick={onSave} isLoading={saving} isDisabled={!canSave || !dirty || !draft.trim()}>Save SME input</Button>
        <Button variant="primary" size="sm" onClick={onRefine} isLoading={refining} isDisabled={!canRefine || dirty}>{refineLabel}</Button>
      </div>
    </div>
    <div className="sme-editor-grid" ref={gridRef} style={height ? { height } : undefined}>
      <nav className="sme-editor-toc" aria-label="Strategy contents">
        <div className="sme-editor-pane-title"><strong>Contents</strong><span className="sme-editor-count">{headings.length}</span></div>
        <div className="sme-editor-toc-items">{headings.map((heading, index) => <button key={`${heading.id}-${index}`} type="button" className={`sme-editor-toc-item level-${heading.level}`} onClick={() => jumpToHeading(heading)}>{heading.number}. {heading.label}</button>)}</div>
      </nav>
      <section className="sme-editor-pane" aria-label="Current strategy">
        <div className="sme-editor-pane-title"><strong>Current strategy</strong><Label color="grey" isCompact>Read-only</Label></div>
        <div className="sme-editor-surface"><MarkdownCodeEditor value={strategy} onChange={() => {}} externalViewRef={strategyViewRef} readOnly changeFilter={rejectAll} scrollInPane label="Current strategy (read-only)" /></div>
      </section>
      <section className="sme-editor-pane" aria-label="SME input">
        <div className="sme-editor-pane-title"><strong>SME input</strong><Label color="blue" isCompact>Editable</Label></div>
        <div className="sme-editor-surface"><MarkdownCodeEditor value={draft} onChange={onDraftChange} scrollInPane label="SME input" placeholder="Constraints, architecture direction, component preferences, or risks the refined strategy must account for." /></div>
      </section>
    </div>
  </div>;
}
