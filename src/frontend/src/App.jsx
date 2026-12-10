import { useEffect, useMemo, useRef, useState } from "react";
import TestEditorPage from "./editor/TestEditorPage";
import SmeEditor from "./editor/SmeEditor";
import {
  Alert,
  Button,
  Card,
  CardBody,
  CardTitle,
  EmptyState,
  EmptyStateBody,
  Form,
  FormGroup,
  Label,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  MenuToggle,
  Page,
  PageSection,
  Popover,
  SearchInput,
  Select,
  SelectOption as PatternFlySelectOption,
  Spinner,
  Tab,
  Tabs,
  TextArea,
  TextInput,
  Title,
  ToggleGroup,
  ToggleGroupItem,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
} from "@patternfly/react-core";

const api = async (path, options) => {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item) => `${Array.isArray(item.loc) ? item.loc.join(".") : "Request"}: ${item.msg || "validation failed"}`).join("; ")
      : body.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.json();
};

function SelectOption({ value, children, ...props }) {
  return <PatternFlySelectOption {...props} value={value}>{children ?? value}</PatternFlySelectOption>;
}

const browserLocation = () => `${window.location.pathname}${window.location.search}`;

function parseRoute(locationPath) {
  const url = new URL(locationPath, window.location.origin);
  const pathname = url.pathname.replace(/\/+$/, "") || "/";
  const mode = url.searchParams.get("mode");
  const stage = url.searchParams.get("stage");
  if (pathname === "/test-editor") return { kind: "test-editor" };
  if (pathname === "/" || pathname === "/features") return { kind: "portfolio" };
  if (pathname === "/features/new") return { kind: "create", draft: url.searchParams.get("draft") };
  const featureMatch = pathname.match(/^\/features\/([^/]+)$/);
  if (featureMatch) return { kind: "feature", id: decodeURIComponent(featureMatch[1]), mode, stage, view: url.searchParams.get("view") };
  const stratMatch = pathname.match(/^\/strats\/([^/]+)$/);
  if (stratMatch) return { kind: "strat", ticket: decodeURIComponent(stratMatch[1]), mode: "strat" };
  return { kind: "portfolio" };
}

const actionLabels = {
  confirm_intent: "Save draft",
  run_review: "Assess RFE",
  prepare_rfe: "Create RFE",
  submit_rfe: "Create & submit RFE",
  clone_strat: "Clone RFE → STRAT (CI simulation)",
  save_sme_input: "Save SME input",
  refine_strat: "Refine strategy",
  review_strat: "Review strategy",
  jira_review: "Run CI re-evaluation (refine → review)",
  push_strat: "Push to Jira with review verdict",
  signoff_strat: "Sign off STRAT",
  regenerate_strategy: "Regenerate strategy",
  push_ci: "Push to Jira for review",
  set_target_version: "Approve request",
  save_rfe_markdown: "Save RFE Markdown",
  review_rfe: "Review RFE",
  run_rfe_quality_gate: "Run RFE quality gate (CI)",
  run_epic_decomposition: "Create epics (CI)",
  cancel_process: "Cancel process",
  sync_jira: "Sync with Jira",
};

const retryLabels = {
  run_review: "Retry RFE assessment",
  prepare_rfe: "Retry RFE creation",
  review_rfe: "Retry RFE review",
  submit_rfe: "Retry create & submit",
  run_rfe_quality_gate: "Retry RFE quality gate (CI)",
  clone_strat: "Retry STRAT creation (CI simulation)",
  refine_strat: "Retry STRAT refinement",
  review_strat: "Retry STRAT review",
  jira_review: "Retry CI re-evaluation (refine → review)",
  push_strat: "Retry STRAT push",
  signoff_strat: "Retry STRAT sign-off",
  run_epic_decomposition: "Retry epic creation (CI)",
};

function stateVariant(value) {
  if (/needs|review|draft/i.test(value)) return "orange";
  if (/ready|approved|submitted|done/i.test(value)) return "green";
  if (/ci|refin/i.test(value)) return "blue";
  return "grey";
}

function compactDescription(value, maxLength = 220) {
  const text = String(value || "").replace(/\s+/g, " ").trim();
  if (text.length <= maxLength) return text;
  const shortened = text.slice(0, maxLength);
  const boundary = shortened.lastIndexOf(" ");
  return `${shortened.slice(0, boundary > maxLength * 0.7 ? boundary : maxLength)}…`;
}

function Header({ onHome, onCreate, onReview }) {
  return (
    <PageSection variant="dark" className="app-header" padding={{ default: "noPadding" }}>
      <div className="header-inner">
        <button className="brand-button" onClick={onHome} type="button">
          <span className="brand-mark">A</span>
          <span><small>AI SDLC</small><strong>Front Door</strong></span>
        </button>
        <div className="header-actions">
          <Button variant="primary" onClick={onCreate}>+ Create feature</Button>
          <Button className="review-strat-button" variant="plain" onClick={onReview}>Review STRAT</Button>
          <span className="identity">James Tanner</span>
        </div>
      </div>
    </PageSection>
  );
}

function FeatureRows({ items, onSelect }) {
  return <div className="feature-list">{items.map((item) => <button className="feature-row" key={item.id} onClick={() => onSelect(item.id)} type="button">
    <div className="feature-main"><span className="feature-icon">↗</span><span><strong>{item.title}</strong><small className="feature-summary" title={item.description}>{compactDescription(item.description, 180)}</small></span></div>
    <div><a>{item.rfe.key}</a><small>{item.rfe.state}</small></div>
    <div>{item.strat ? <><a>{item.strat.key}</a><small>{item.strat.state}</small></> : <small>Not cloned</small>}</div>
    <div><Label color={stateVariant(item.state)}>{item.state}</Label></div>
    <div><strong>{item.next_action}</strong></div>
    <div className="row-arrow">→</div>
  </button>)}</div>;
}

function Portfolio({ features, search, setSearch, onSelect, onCreate, onReview, loading }) {
  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return features.filter((item) => !needle || JSON.stringify(item).toLowerCase().includes(needle));
  }, [features, search]);
  const isSubmitted = (item) => item.rfe?.state === "Submitted" || /^RHAIRFE-\d+$/.test(item.rfe?.key || "");
  const workInProgress = filtered.filter((item) => item.id.startsWith("feature-") && !isSubmitted(item));
  const activeFeatures = filtered.filter((item) => isSubmitted(item) || !item.id.startsWith("feature-"));

  return (
    <PageSection className="portfolio-page">
      <nav className="breadcrumbs landing-breadcrumb" aria-label="Breadcrumb"><span aria-current="page">Features</span></nav>
      <div className="portfolio-hero">
        <div><Title headingLevel="h1" size="4xl">Features</Title><p>One place to move from product intent to an engineering-ready strategy.</p></div>
        <div className="hero-actions"><Button variant="primary" onClick={onCreate}>+ Create feature</Button><Button variant="secondary" onClick={onReview}>Review STRAT</Button></div>
      </div>
      <Card>
        <CardTitle>Feature workspace</CardTitle>
        <CardBody>
          <Toolbar className="portfolio-toolbar"><ToolbarContent><ToolbarItem className="toolbar-grow"><SearchInput value={search} onChange={(_, value) => setSearch(value)} onClear={() => setSearch("")} placeholder="Search features or tickets" /></ToolbarItem><ToolbarItem>{filtered.length} of {features.length} features</ToolbarItem></ToolbarContent></Toolbar>
          {loading ? <div className="centered"><Spinner /></div> : filtered.length === 0 ? <EmptyState><Title headingLevel="h2" size="lg">No matching features</Title><EmptyStateBody>Try a feature name, RFE key, STRAT key, or current state.</EmptyStateBody></EmptyState> : <>
            {workInProgress.length > 0 && <section className="portfolio-section"><div className="portfolio-section-heading"><div><Title headingLevel="h2" size="lg">Work in progress</Title><p>Resume local drafts and continue their next action.</p></div><Label color="orange">{workInProgress.length} WIP</Label></div><FeatureRows items={workInProgress} onSelect={onSelect} /></section>}
            {activeFeatures.length > 0 && <section className="portfolio-section"><div className="portfolio-section-heading"><div><Title headingLevel="h2" size="lg">Active features</Title><p>Submitted RFEs and linked strategy work.</p></div><Label color="blue">{activeFeatures.length}</Label></div><FeatureRows items={activeFeatures} onSelect={onSelect} /></section>}
          </>}
        </CardBody>
        <div className="card-footer">Jira remains the workflow system of record</div>
      </Card>
    </PageSection>
  );
}

function CreateFeatureWorkspace({ onBack, onDraftSaved, onAssess, initialDraft }) {
  const [form, setForm] = useState(() => initialDraft ? { title: initialDraft.title, ...initialDraft.rfe.input } : { title: "", problem: "", customers: "", justification: "", success: "", priority: "Normal" });
  const [priorityOpen, setPriorityOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState(initialDraft);
  const [assessing, setAssessing] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { if (initialDraft) { setDraft(initialDraft); setForm({ title: initialDraft.title, ...initialDraft.rfe.input }); } }, [initialDraft?.id]);
  const update = (key) => (_, value) => setForm((current) => ({ ...current, [key]: value }));
  const draftDirty = Boolean(draft) && (form.title.trim() !== draft.title || ["problem", "customers", "justification", "success", "priority"].some((key) => (form[key] || "") !== (draft.rfe.input?.[key] || "")));
  const assessmentRunning = draft?.rfe?.assessment?.status === "running";
  const submit = async (event) => {
    event.preventDefault(); setSaving(true); setError("");
    if (draft && !draftDirty) { setSaving(false); return; }
    const path = draft ? `/api/features/${draft.id}/actions` : "/api/features";
    const body = draft ? { action: "confirm_intent", title: form.title, rfe_input: form } : form;
    try { const item = await api(path, { method: "POST", body: JSON.stringify(body) }); setDraft(item); onDraftSaved(item); }
    catch (err) { setError(err.message); } finally { setSaving(false); }
  };
  const assessDraft = async () => {
    if (!draft) return;
    setAssessing(true); setError("");
    try { await onAssess(draft); }
    catch (err) { setError(err.message); setAssessing(false); }
  };
  const formComplete = [form.title, form.problem, form.customers, form.justification, form.success].every((value) => value.trim());
  const steps = [
    { label: "Create and submit RFE (human/local)", skills: ["Human input", "/assess-rfe:assess-rfe", "/rfe-creator:rfe.create", "/rfe-creator:rfe-review", "/rfe-creator:rfe-submit"], state: "active" },
    { label: "RFE quality gate (CI)", skills: ["/rfe-creator:rfe.auto-fix", "scripts/submit.py --auto-approve"], state: "waiting" },
    { label: "Approval (human)", skills: ["Human approval"], state: "waiting" },
    { label: "Create initial STRAT (CI)", skills: ["/strat-creator:strategy-create", "/strat-creator:strategy-refine", "push_refined_strategies.py", "/strat-creator:strategy-review"], state: "waiting" },
    { label: "SME input (human/local)", skills: ["/strat-creator:strategy-pull", "Human input", "/strat-creator:strategy-refine", "/strat-creator:strategy-review", "/strat-creator:strategy-push"], state: "waiting" },
    { label: "CI re-evaluation: refine → review", skills: ["/strat-creator:strategy-refine", "push_refined_strategies.py", "/strat-creator:strategy-review"], state: "waiting" },
    { label: "Sign off STRAT (human)", skills: ["/strat-creator:strategy-pull", "/strat-creator:strategy-signoff"], state: "locked" },
    { label: "Create epics (CI)", skills: ["epic-creator/scripts/fetch_strategy.py", "epic-creator/scripts/fetch-architecture-context.sh", "epic-creator/scripts/fetch_components.py", "/epic-creator:epic-decompose", "epic-creator/scripts/submit.py"], state: "locked" },
  ];
  return <PageSection className="workspace-page"><nav className="breadcrumbs" aria-label="Breadcrumb"><Button variant="link" onClick={onBack}>Features</Button><span>/</span><span aria-current="page">Create feature</span></nav><div className="workspace-heading"><div><Label color="blue">New feature</Label><Title headingLevel="h1">Create feature</Title><p>Capture the business intent first. The approved RFE becomes the starting point for STRAT refinement.</p></div><div><Label color="orange">RFE-first</Label><p className="ticket-line">Local · {draft ? "draft saved" : "draft only"}</p></div></div>{error && <Alert variant="danger" title={error} isInline className="workspace-alert" />}<div className="workspace-grid create-workspace-grid"><aside><Card><CardTitle>Lifecycle</CardTitle><CardBody><Workflow steps={steps} selectedIndex={0} /></CardBody></Card><Card><CardTitle>Next action</CardTitle><CardBody><strong>{draft ? (draftDirty ? "Save draft" : "Assess RFE") : "Save draft"}</strong><p className="helper">{draft ? "Save any edits before starting or repeating the assessment." : "Capture the required business intent first. The draft can then be assessed and corrected before an RFE is created."}</p></CardBody></Card></aside><main><Card><CardTitle>Business intent <Label color="orange">Human-owned</Label></CardTitle><CardBody><p className="helper">This is the WHAT/WHY input that will seed the RFE. Keep it focused on user value and measurable outcomes.</p><Form onSubmit={submit}><FormGroup label="Feature title" isRequired fieldId="new-title"><TextInput id="new-title" isRequired value={form.title} onChange={update("title")} placeholder="What capability should exist?" /></FormGroup><FormGroup label="User problem" isRequired fieldId="new-problem"><TextArea id="new-problem" isRequired value={form.problem} onChange={update("problem")} rows={5} placeholder="What problem are customers experiencing?" /></FormGroup><FormGroup label="Affected customers" isRequired fieldId="new-customers"><TextInput id="new-customers" isRequired value={form.customers} onChange={update("customers")} placeholder="Who is affected?" /></FormGroup><FormGroup label="Business justification" isRequired fieldId="new-justification"><TextArea id="new-justification" value={form.justification} onChange={update("justification")} placeholder="What evidence or business need supports this?" /></FormGroup><FormGroup label="Success criteria" isRequired fieldId="new-success"><TextArea id="new-success" value={form.success} onChange={update("success")} placeholder="How will we know the problem is solved?" /></FormGroup><FormGroup label="Priority" fieldId="new-priority"><Select id="new-priority" toggle={(toggleRef) => <MenuToggle ref={toggleRef} onClick={() => setPriorityOpen((open) => !open)} isExpanded={priorityOpen}>{form.priority}</MenuToggle>} isOpen={priorityOpen} onOpenChange={setPriorityOpen} selected={form.priority} onSelect={(_, value) => { setForm((current) => ({ ...current, priority: value })); setPriorityOpen(false); }}><SelectOption value="Blocker" /><SelectOption value="Critical" /><SelectOption value="Major" /><SelectOption value="Normal" /><SelectOption value="Minor" /></Select></FormGroup><div className="panel-actions"><Button type="submit" variant="primary" isLoading={saving ? true : undefined} isDisabled={saving || assessing || assessmentRunning || !formComplete || (draft ? !draftDirty : false)}>{draft && !draftDirty ? "Draft saved" : "Save draft"}</Button>{draft && <Button className={`assess-rfe-button ${!draftDirty ? "needs-assessment" : ""}`} type="button" variant="secondary" onClick={assessDraft} isLoading={assessing ? true : undefined} isDisabled={assessing || assessmentRunning || draftDirty}>Assess RFE</Button>}<Button type="button" variant="link" onClick={onBack}>Cancel</Button></div></Form></CardBody></Card></main><aside><Card><CardTitle>What happens next</CardTitle><CardBody><div className="guidance-list"><div><strong>1. Assess the draft</strong><span>Rubric checks surface gaps in the business intent.</span></div><div><strong>2. Create RFE</strong><span>After the rubric passes, create the real RFE.</span></div><div><strong>3. Clone into STRAT</strong><span>Only an approved RFE can seed the initial STRAT.</span></div></div></CardBody></Card><Card><CardTitle>Authority</CardTitle><CardBody><p className="helper">You own the business problem, customers, justification, and success criteria. The coordinator helps shape the artifact; it does not choose implementation.</p></CardBody></Card></aside></div></PageSection>;
}

function StratLookupModal({ isOpen, onClose, onOpen }) {
  const [key, setKey] = useState("RHAISTRAT-");
  return <Modal isOpen={isOpen} onClose={onClose} aria-labelledby="strat-lookup-title" width="min(640px, calc(100vw - 32px))" className="strat-lookup-modal">
    <ModalHeader title="Review a STRAT" labelId="strat-lookup-title" description="Enter an existing STRAT ticket to open its review workspace." />
    <ModalBody>
      <Form><FormGroup label="STRAT ticket" fieldId="strat-key" isRequired><TextInput id="strat-key" value={key} onChange={(_, value) => setKey(value)} placeholder="RHAISTRAT-42" /></FormGroup></Form>
    </ModalBody>
    <ModalFooter><Button variant="primary" onClick={() => onOpen(key)}>Open STRAT</Button><Button variant="link" onClick={onClose}>Cancel</Button></ModalFooter>
  </Modal>;
}

function Workflow({ steps, selectedIndex, onSelect }) {
  return <div className="workflow">{steps.map((step, index) => <button className={`workflow-step ${step.state} ${index === selectedIndex ? "selected" : ""}`} key={step.label} type="button" onClick={() => onSelect?.(index)} disabled={!onSelect} aria-current={index === selectedIndex ? "step" : undefined}>
    <span className="workflow-marker">{step.state === "done" ? "✓" : step.state === "active" ? "●" : step.state === "skipped" ? "–" : "○"}</span>
    <div className="workflow-copy"><div className="workflow-label">{step.label}</div><ul className="workflow-skills">{(step.skills || ["Human action"]).map((skill, index) => { const skillState = step.skill_states?.[index] || (step.state === "done" ? "done" : step.state === "active" && index === 0 ? "active" : "waiting"); return <li className={`workflow-skill ${skillState}`} key={skill}><span aria-hidden="true">{skillState === "done" ? "✓" : skillState === "active" ? "●" : skillState === "skipped" ? "–" : "○"}</span>{skill}</li>; })}</ul></div>
    <small>{step.state}</small>
  </button>)}</div>;
}

function renderInlineMarkdown(value, keyPrefix) {
  const pattern = /(\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|`([^`]+)`|\*\*([^*]+)\*\*|__([^_]+)__|\*([^*]+)\*|_([^_]+)_)/g;
  const parts = [];
  let lastIndex = 0;
  let match;
  while ((match = pattern.exec(value)) !== null) {
    if (match.index > lastIndex) parts.push(value.slice(lastIndex, match.index));
    if (match[2]) parts.push(<a key={`${keyPrefix}-link-${match.index}`} href={match[3]} target="_blank" rel="noreferrer">{match[2]}</a>);
    else if (match[4]) parts.push(<code key={`${keyPrefix}-code-${match.index}`}>{match[4]}</code>);
    else if (match[5] || match[6]) parts.push(<strong key={`${keyPrefix}-strong-${match.index}`}>{match[5] || match[6]}</strong>);
    else parts.push(<em key={`${keyPrefix}-em-${match.index}`}>{match[7] || match[8]}</em>);
    lastIndex = pattern.lastIndex;
  }
  if (lastIndex < value.length) parts.push(value.slice(lastIndex));
  return parts.length ? parts : value;
}

function MarkdownContent({ markdown }) {
  if (!markdown?.trim()) return null;
  const lines = markdown.replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  let paragraph = [];
  let list = null;
  let code = null;

  const flushParagraph = () => {
    if (paragraph.length) {
      blocks.push(<p key={`paragraph-${blocks.length}`}>{renderInlineMarkdown(paragraph.join(" "), `paragraph-${blocks.length}`)}</p>);
      paragraph = [];
    }
  };
  const flushList = () => {
    if (!list) return;
    const ListTag = list.ordered ? "ol" : "ul";
    blocks.push(<ListTag key={`list-${blocks.length}`}>{list.items.map((item, index) => <li key={index}>{renderInlineMarkdown(item, `list-${blocks.length}-${index}`)}</li>)}</ListTag>);
    list = null;
  };
  const flushCode = () => {
    if (!code) return;
    blocks.push(<pre key={`code-block-${blocks.length}`}><code>{code.lines.join("\n")}</code></pre>);
    code = null;
  };

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    if (/^\s*```/.test(line)) {
      flushParagraph();
      flushList();
      if (code) flushCode();
      else code = { lines: [] };
      continue;
    }
    if (code) {
      code.lines.push(line);
      continue;
    }
    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }
    if (/^\s*((-\s*){3,}|(_\s*){3,}|(\*\s*){3,})$/.test(line)) {
      flushParagraph();
      flushList();
      blocks.push(<hr key={`rule-${blocks.length}`} />);
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    if (heading) {
      flushParagraph();
      flushList();
      const Heading = `h${heading[1].length}`;
      blocks.push(<Heading key={`heading-${blocks.length}`}>{renderInlineMarkdown(heading[2], `heading-${blocks.length}`)}</Heading>);
      continue;
    }
    const quote = line.match(/^>\s?(.*)$/);
    if (quote) {
      flushParagraph();
      flushList();
      blocks.push(<blockquote key={`quote-${blocks.length}`}>{renderInlineMarkdown(quote[1], `quote-${blocks.length}`)}</blockquote>);
      continue;
    }
    const orderedItem = line.match(/^\s*\d+[.)]\s+(.+)$/);
    const unorderedItem = line.match(/^\s*[-*+]\s+(.+)$/);
    if (orderedItem || unorderedItem) {
      flushParagraph();
      const ordered = Boolean(orderedItem);
      if (!list || list.ordered !== ordered) {
        flushList();
        list = { ordered, items: [] };
      }
      list.items.push((orderedItem || unorderedItem)[1]);
      continue;
    }
    const tableSeparator = index + 1 < lines.length && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$/.test(lines[index + 1]);
    if (/^\s*\|/.test(line) && tableSeparator) {
      flushParagraph();
      flushList();
      const headers = line.replace(/^\s*\|\s*|\s*\|\s*$/g, "").split(/\s*\|\s*/);
      const rows = [];
      index += 2;
      while (index < lines.length && /^\s*\|/.test(lines[index]) && lines[index].trim()) {
        rows.push(lines[index].replace(/^\s*\|\s*|\s*\|\s*$/g, "").split(/\s*\|\s*/));
        index += 1;
      }
      index -= 1;
      blocks.push(<table key={`table-${blocks.length}`}><thead><tr>{headers.map((header, cellIndex) => <th key={cellIndex}>{renderInlineMarkdown(header, `table-head-${blocks.length}-${cellIndex}`)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headers.map((_, cellIndex) => <td key={cellIndex}>{renderInlineMarkdown(row[cellIndex] || "", `table-cell-${blocks.length}-${rowIndex}-${cellIndex}`)}</td>)}</tr>)}</tbody></table>);
      continue;
    }
    paragraph.push(line.trim());
  }
  flushParagraph();
  flushList();
  flushCode();
  return <div className="markdown-content">{blocks}</div>;
}

function StrategyReviewResults({ review, verdict }) {
  if (!review) return null;
  if (review.status === "running") return <div className="assessment-results assessment-pending"><div className="assessment-heading"><div><strong>STRAT review output</strong><span>Waiting for the STRAT rubric review to finish.</span></div><Label color="blue">Running</Label></div></div>;
  if (review.status === "error") return <div className="assessment-results assessment-fail"><div className="assessment-heading"><div><strong>STRAT review unavailable</strong><span>{review.summary}</span></div><Label color="red">Error</Label></div></div>;
  const passed = review.pass === true || review.status === "passed";
  const score = review.score ?? review.total;
  const executionMode = review.execution_mode === "ci-simulation" ? "CI simulation" : "Human/local";
  return <div className={`assessment-results ${passed ? "assessment-pass" : "assessment-fail"}`}><div className="assessment-heading"><div><strong>{passed ? "STRAT review passed" : "STRAT needs revision"}</strong><span>{review.recommendation ? `Recommendation: ${review.recommendation}` : "STRAT review completed"}</span></div><Label color={passed ? "green" : "orange"}>{score != null ? `Score ${score}` : passed ? "Passed" : "Revise"}</Label></div><MarkdownContent markdown={review.markdown || review.summary} /><small className="assessment-source">{executionMode} · strat-creator review{review.artifact_path ? ` · ${review.artifact_path}` : ""}</small>{verdict?.source === "sme-review" && <small className="assessment-source verdict-source">Published to Jira as the rubric verdict with the pushed strategy (SHA-256 {verdict.strategy_sha256?.slice(0, 12)}…); CI re-evaluation skipped{verdict.model ? ` · ${verdict.model}` : ""}</small>}</div>;
}

function AssessmentResults({ assessment, strat, mode }) {
  if (mode === "epic") {
    const epics = strat?.epics;
    if (!epics) return null;
    if (epics.status === "running") return <div className="assessment-results assessment-pending"><div className="assessment-heading"><div><strong>Epic CI output</strong><span>Decomposition, review, and Jira submission are running.</span></div><Label color="blue">Running</Label></div></div>;
    if (epics.status === "error") return <div className="assessment-results assessment-fail"><div className="assessment-heading"><div><strong>Epic CI unavailable</strong><span>{epics.summary}</span></div><Label color="red">Failed</Label></div></div>;
    return <div className="assessment-results assessment-pass"><div className="assessment-heading"><div><strong>Epics created</strong><span>{(epics.jira_epics || []).length} child Jira Epics are visible under {strat?.key}.</span></div><Label color="green">Submitted</Label></div></div>;
  }
  if (mode === "strat") return <StrategyReviewResults review={strat?.jira_review || strat?.review} verdict={strat?.jira_review ? null : strat?.verdict} />;
  if (!assessment) return null;
  if (assessment.status === "running") return <div className="assessment-results assessment-pending"><div className="assessment-heading"><div><strong>Parsed assessment output</strong><span>Waiting for Claude to finish and write the rubric result.</span></div><Label color="blue">Running</Label></div></div>;
  if (assessment.status === "error") return <div className="assessment-results assessment-fail"><div className="assessment-heading"><div><strong>Assessment output unavailable</strong><span>{assessment.summary}</span></div><Label color="red">Error</Label></div></div>;
  const stale = Boolean(assessment.stale);
  return <div className={`assessment-results ${stale ? "" : assessment.pass ? "assessment-pass" : "assessment-fail"}`}><div className="assessment-heading"><div><strong>{stale ? "Previous assessment" : assessment.pass ? "Assessment passed" : "Corrections required"}</strong><span>{stale ? `${assessment.summary} Draft changed — assess again to update this result.` : assessment.summary}</span></div><Label color={stale ? "orange" : assessment.pass ? "green" : "orange"}>{stale ? "Outdated" : `${assessment.total}/10`}</Label></div><div className="assessment-criteria">{(assessment.criteria || []).map((criterion) => <div key={criterion.name}><span>{criterion.name}</span><strong>{criterion.score}/2</strong><small>{criterion.feedback}</small></div>)}</div><small className="assessment-source">Local assess-rfe result · {assessment.model}</small></div>;
}

function agentRunsForMode(mode, { assessment, preparation, qualityGate, strat, epics }) {
  const candidates = mode === "rfe" ? [
    ["rfe-assessment", "Assess RFE", assessment],
    ["rfe-preparation", "Prepare RFE", preparation],
    ["rfe-review", "Review RFE", preparation?.review],
    ["rfe-submission", "Submit RFE", preparation?.submission],
    ["rfe-quality-gate", "RFE quality gate", qualityGate],
  ] : mode === "strat" ? [
    ["strat-creation", "Create strategy", strat?.creation],
    ["strat-pull", "Pull strategy", strat?.pull],
    ["strat-refinement", "Refine strategy", strat?.refine],
    ["strat-review", "Review strategy", strat?.review],
    ["strat-push", "Push strategy", strat?.push],
    ["strat-jira-review", "Jira re-evaluation", strat?.jira_review],
    ["strat-signoff", "Sign off strategy", strat?.signoff],
  ] : [
    ["epic-decomposition", "Create epics", epics],
    ["epic-submission", "Submit epics", epics?.submission],
  ];
  return candidates.filter(([, , log]) => log?.status || log?.stdout?.length || log?.parsed_stdout?.length).map(([id, label, log]) => ({ id, label, log }));
}

function LiveAssessmentLog({ assessment, preparation, qualityGate, strat, epics, mode }) {
  const runs = useMemo(() => agentRunsForMode(mode, { assessment, preparation, qualityGate, strat, epics }), [mode, assessment, preparation, qualityGate, strat, epics]);
  const latestRun = [...runs].reverse().find(({ log }) => log?.status === "running") || runs.at(-1);
  const [selectedRunId, setSelectedRunId] = useState(latestRun?.id || "");
  const [runSelectOpen, setRunSelectOpen] = useState(false);
  useEffect(() => setSelectedRunId(latestRun?.id || ""), [mode]);
  useEffect(() => {
    if (!runs.some(({ id }) => id === selectedRunId)) setSelectedRunId(latestRun?.id || "");
  }, [runs, selectedRunId, latestRun?.id]);
  const selectedRun = runs.find(({ id }) => id === selectedRunId) || latestRun;
  const activeLog = selectedRun?.log;
  const stdout = activeLog?.stdout?.length ? activeLog.stdout : activeLog?.submission?.stdout || [];
  const parsed = activeLog?.parsed_stdout?.length ? activeLog.parsed_stdout : activeLog?.submission?.parsed_stdout || [];
  const [view, setView] = useState("parsed");
  const [isOpen, setIsOpen] = useState(false);
  const previewRef = useRef(null);
  const fullOutputRef = useRef(null);
  const fullOutputPinned = useRef(true);
  const isRunning = activeLog?.status === "running";
  const rawOutput = stdout.length ? stdout.join("\n") : "Waiting for the Claude session to start…";
  const parsedOutput = parsed.length ? parsed.join("\n\n") : activeLog?.summary || "Waiting for parsed Claude messages…";
  const effectiveView = isRunning && parsed.length <= 1 ? "raw" : view;
  const output = effectiveView === "raw" ? rawOutput : parsedOutput;
  const viewLabel = effectiveView === "raw" ? "Raw stdout" : "Parsed output";
  useEffect(() => { if (previewRef.current) previewRef.current.scrollTop = previewRef.current.scrollHeight; }, [stdout.length, parsed.length, view]);
  useEffect(() => { if (isOpen && fullOutputRef.current && fullOutputPinned.current) fullOutputRef.current.scrollTop = fullOutputRef.current.scrollHeight; }, [stdout.length, parsed.length, view, isOpen]);
  const openLog = () => { fullOutputPinned.current = true; setIsOpen(true); };
  const handleFullOutputScroll = () => { const element = fullOutputRef.current; if (element) fullOutputPinned.current = element.scrollHeight - element.scrollTop - element.clientHeight < 24; };
  const handlePreviewKeyDown = (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openLog(); } };
  const stale = Boolean(activeLog?.stale);
  const historical = Boolean(selectedRun && latestRun && selectedRun.id !== latestRun.id);
  const statusLabel = isRunning ? "Running" : stale ? "Outdated" : ["ready", "passed"].includes(activeLog?.status) ? "Ready" : activeLog?.status === "submitted" ? "Submitted" : activeLog?.status === "signed_off" ? "Signed off" : activeLog?.pass ? "Passed" : activeLog?.status === "error" ? "Failed" : "Needs revision";
  const stageLabel = mode === "rfe" ? "RFE" : mode === "strat" ? "STRAT" : "EPICs";
  return <><Card className="live-assessment-card"><CardTitle><div className="log-card-heading"><span className="live-title"><span className={`live-indicator ${isRunning ? "is-running" : ""}`}></span>Claude runs · {stageLabel}</span>{activeLog && <Label color={historical ? "grey" : isRunning ? "blue" : stale ? "orange" : ["ready", "signed_off"].includes(activeLog.status) || activeLog.pass ? "green" : activeLog.status === "error" ? "red" : "orange"}>{historical ? "Historical" : statusLabel}</Label>}</div></CardTitle><CardBody>{runs.length ? <><div className="run-history-controls"><Select aria-label={`${stageLabel} Claude run`} toggle={(toggleRef) => <MenuToggle ref={toggleRef} onClick={() => setRunSelectOpen((open) => !open)} isExpanded={runSelectOpen} isFullWidth><span className="run-select-label"><span>{selectedRun?.label}</span><small>{statusLabel}</small></span></MenuToggle>} isOpen={runSelectOpen} onOpenChange={setRunSelectOpen} selected={selectedRun?.id} onSelect={(_, value) => { setSelectedRunId(value); setRunSelectOpen(false); }} popperProps={{ appendTo: "inline" }}>{runs.map((run) => <SelectOption key={run.id} value={run.id}>{run.label} · {run.log?.status || "complete"}</SelectOption>)}</Select><span className="run-count">{runs.length} {runs.length === 1 ? "run" : "runs"}</span>{historical && <Button variant="link" isInline onClick={() => setSelectedRunId(latestRun.id)}>Return to latest</Button>}</div><div className="log-view-toolbar"><div className="log-view-toggle" role="group" aria-label="Claude output view"><Button size="sm" variant={view === "parsed" ? "secondary" : "plain"} aria-pressed={view === "parsed"} onClick={() => setView("parsed")}>Parsed</Button><Button size="sm" variant={view === "raw" ? "secondary" : "plain"} aria-pressed={view === "raw"} onClick={() => setView("raw")}>Raw</Button></div></div>{stale && <div className="stdout-running"><span>This output is from the previous draft. Assess again after saving your changes.</span></div>}<pre className="live-stdout live-stdout-preview" ref={previewRef} role="button" tabIndex="0" aria-label={`Open full ${viewLabel} log`} onClick={openLog} onKeyDown={handlePreviewKeyDown}>{output}</pre></> : <EmptyState><Title headingLevel="h3" size="md">No Claude runs yet</Title><EmptyStateBody>Runs for this lifecycle group will appear here.</EmptyStateBody></EmptyState>}</CardBody></Card><Modal title={`${selectedRun?.label || "Claude"} · ${viewLabel.toLowerCase()}`} isOpen={isOpen} onClose={() => setIsOpen(false)} variant="large" className="claude-log-modal" actions={<Button variant="primary" onClick={() => setIsOpen(false)}>Close</Button>}><pre className="live-stdout live-stdout-full" ref={fullOutputRef} onScroll={handleFullOutputScroll} aria-live="polite">{output}</pre></Modal></>;
}

function RfePreview({ preview }) {
  if (!preview) return null;
  if (preview.status === "running") return <Card className="rfe-preview-card"><CardTitle><span>Proposed Jira RFE</span><Label color="blue">Preparing</Label></CardTitle><CardBody><p className="helper">The rfe.create skill is shaping the final artifact that will be submitted to Jira.</p></CardBody></Card>;
  if (preview.status === "error") return <Card className="rfe-preview-card preview-error"><CardTitle><span>Proposed Jira RFE</span><Label color="red">Failed</Label></CardTitle><CardBody><p className="helper">{preview.summary}</p></CardBody></Card>;
  if (["ready", "stale"].includes(preview.status)) return null;
  const review = preview.review;
  const reviewPassed = review?.status === "passed" && review.pass && !review.stale;
  const reviewRunning = review?.status === "running";
  const label = preview.stale || review?.stale ? "Review required" : reviewRunning ? "Reviewing" : reviewPassed ? "Reviewed" : "Needs review";
  const color = reviewPassed ? "green" : reviewRunning ? "blue" : "orange";
  return <Card className="rfe-preview-card"><CardTitle><span>Proposed Jira RFE</span><Label color={color}>{label}</Label></CardTitle><CardBody><p className="helper">The Markdown editor above writes directly to the local artifact that will become the Jira description.</p>{review && !reviewRunning && <p className="helper">Final review: {reviewPassed ? `passed${review.score != null ? ` (${review.score})` : ""}` : review.status === "error" ? review.summary : "changes requested"}. {review.stale ? "The artifact changed; review it again." : ""}</p>}</CardBody></Card>;
}

function MarkdownEditor({ preview, onAction, busy }) {
  const [markdown, setMarkdown] = useState(preview.markdown || "");
  const review = preview.review;
  const submission = preview.submission;
  const dirty = markdown !== (preview.markdown || "");
  const reviewRunning = review?.status === "running";
  const submissionRunning = submission?.status === "running";
  const reviewPassed = review?.status === "passed" && review.pass && !review.stale;
  useEffect(() => setMarkdown(preview.markdown || ""), [preview.markdown]);
  const reviewLabel = submissionRunning ? "Creating RFE" : reviewRunning ? "Reviewing" : reviewPassed ? "Reviewed" : review?.stale || dirty ? "Review required" : "Needs review";
  const reviewColor = reviewPassed ? "green" : reviewRunning ? "blue" : "orange";
  return <Card className="rfe-markdown-editor"><CardTitle><span>RFE Markdown</span><span className="rfe-editor-labels"><Label color="orange">Human-owned</Label><Label color={reviewColor}>{reviewLabel}</Label></span></CardTitle><CardBody><p className="helper">Edit the prepared RFE directly. Changes are saved to the artifact under <code>artifacts/rfe-tasks/</code>; review it again before creating the Jira issue.</p><TextArea className="rfe-markdown-input" aria-label="RFE Markdown" value={markdown} onChange={(_, value) => setMarkdown(value)} rows={32} resizeOrientation="vertical" /><div className="panel-actions"><Button variant="secondary" onClick={() => onAction("save_rfe_markdown", { markdown })} isDisabled={!dirty || busy || reviewRunning || submissionRunning}>{actionLabels.save_rfe_markdown}</Button><Button variant="primary" isLoading={reviewRunning} onClick={() => onAction("review_rfe", { markdown })} isDisabled={busy || reviewRunning || submissionRunning || !markdown.trim()}>{review?.stale || dirty ? "Review edited RFE" : actionLabels.review_rfe}</Button>{reviewPassed && <Button className={submissionRunning ? "create-rfe-button creating-rfe" : "create-rfe-button"} variant="secondary" isLoading={submissionRunning} onClick={() => onAction("submit_rfe")} isDisabled={busy || dirty || submissionRunning}>{actionLabels.submit_rfe}</Button>}</div>{dirty && <small className="editor-dirty-note">Unsaved changes will be saved before the review starts.</small>}</CardBody></Card>;
}

function RfeMarkdownDocument({ feature }) {
  const markdown = feature.rfe.preview?.markdown || feature.description || "No RFE Markdown is available.";
  return <Card className="rfe-markdown-document"><CardTitle><span>RFE product intent</span><Label color="blue">Jira-backed Markdown</Label></CardTitle><CardBody><p className="helper">This is the RFE content currently represented by the feature. Jira is the system of record after submission.</p><div className="rfe-document-markdown"><MarkdownContent markdown={markdown} /></div></CardBody></Card>;
}

function RfeQualityGate({ feature, onAction, busy }) {
  const labels = feature.rfe.labels || [];
  const gate = feature.rfe.quality_gate || {};
  const passed = gate.status === "passed" || labels.includes("rfe-creator-autofix-rubric-pass");
  const needsAttention = gate.status === "needs_attention" || labels.includes("rfe-creator-needs-attention");
  const running = gate.status === "running";
  const failed = gate.status === "error";
  const status = passed ? "Passed" : needsAttention ? "Needs attention" : failed ? "Failed" : running ? "Running" : feature.rfe.state === "Submitted" ? "Ready to run" : "Not started";
  const color = passed ? "green" : needsAttention || failed ? "orange" : "blue";
  return <Card className="rfe-quality-gate"><CardTitle><span>RFE quality gate</span><Label color={color}>{status}</Label></CardTitle><CardBody><p className="helper">CI runs <code>/rfe-creator:rfe.auto-fix</code> and <code>scripts/submit.py --auto-approve</code> against the Jira RFE in an isolated CI workspace.</p><div className="gate-checks"><div className={`gate-check ${passed ? "pass" : ""}`}><span>{passed ? "✓" : "○"}</span><div><strong>CI rubric gate</strong><small>{passed ? "rfe-creator-autofix-rubric-pass" : needsAttention ? "rfe-creator-needs-attention" : running ? "The CI skills are running" : failed ? gate.summary || "The CI gate failed" : "Ready for the CI skills to run"}</small></div></div></div>{!running && gate.report && <div className="gate-report"><MarkdownContent markdown={gate.report} /></div>}{!running && (gate.submission_output || (!gate.report && gate.summary)) && <details className="gate-submission" open={!gate.report}><summary>Jira submission output</summary><pre>{(gate.submission_output || gate.summary).trim()}</pre></details>}<div className="panel-actions">{!passed && <Button variant="primary" isLoading={running} onClick={() => onAction("run_rfe_quality_gate")} isDisabled={busy || running}>{failed || needsAttention ? actionLabels.run_rfe_quality_gate.replace("Run", "Retry") : actionLabels.run_rfe_quality_gate}</Button>}</div></CardBody></Card>;
}

function extractSmeInput(markdown) {
  if (!markdown) return "";
  const lines = markdown.split(/\r?\n/);
  const headingIndex = lines.findIndex((line) => line.trim().replace(/^#+\s*/, "").trim().toLowerCase() === "staff engineer / sme input");
  if (headingIndex < 0) return "";
  const body = [];
  for (const line of lines.slice(headingIndex + 1)) {
    if (/^#{1,6}\s+\S/.test(line.trim())) break;
    body.push(line);
  }
  const input = body.join("\n").replace(/<!--.*?-->/gs, "").trim();
  const normalizedInput = input.replace(/^[*_`]+|[*_`]+$/g, "").trim();
  if (!normalizedInput || normalizedInput.toLowerCase().startsWith("add technical corrections, architectural direction, component preferences, or domain expertise below")) return "";
  return input;
}

function EpicResults({ feature, onAction, busy }) {
  const epics = feature.epics || {};
  const running = epics.status === "running";
  const failed = epics.status === "error" || epics.status === "cancelled";
  const ready = ["Feature ready", "STRAT feature-ready", "EPIC decomposition failed", "EPIC submission failed"].includes(feature.strat?.state);
  return <>
    <Card className="epic-results-card"><CardTitle><span>Epic decomposition</span><Label color={running ? "blue" : failed ? "red" : epics.status === "submitted" ? "green" : "orange"}>{running ? "Running" : failed ? "Retry required" : epics.status === "submitted" ? "Submitted" : "Ready"}</Label></CardTitle><CardBody>
      <p className="helper">CI runs <code>/epic-creator:epic-decompose</code>, including its review/revise loop, then runs <code>epic-creator/scripts/submit.py</code> to create child Epics in Jira.</p>
      {epics.summary && !running && <details className="gate-submission" open={failed}><summary>{failed ? "Epic CI output" : "Jira submission output"}</summary><pre>{epics.summary.trim()}</pre></details>}
      {epics.decomposition_markdown && <details open><summary>Decomposition proposal</summary><div className="epic-markdown"><MarkdownContent markdown={epics.decomposition_markdown} /></div></details>}
      {epics.review_markdown && <details><summary>Decomposition review</summary><div className="epic-markdown"><MarkdownContent markdown={epics.review_markdown} /></div></details>}
      {(epics.jira_epics || []).length > 0 && <div className="epic-list">{epics.jira_epics.map((epic) => <div className="epic-jira-row" key={epic.key}><strong>{epic.key}</strong><span>{epic.summary}</span><small>{epic.status}</small></div>)}</div>}
      <div className="panel-actions">{(ready || failed) && <Button variant="primary" isLoading={running} onClick={() => onAction("run_epic_decomposition")} isDisabled={busy || running}>{failed ? actionLabels.run_epic_decomposition.replace("Create", "Retry") : actionLabels.run_epic_decomposition}</Button>}</div>
    </CardBody></Card>
  </>;
}

function StrategySnapshotView({ title, snapshot, emptyMessage }) {
  if (!snapshot) return <Card><CardTitle>{title}</CardTitle><CardBody><EmptyState><Title headingLevel="h3" size="md">Snapshot unavailable</Title><EmptyStateBody>{emptyMessage}</EmptyStateBody></EmptyState></CardBody></Card>;
  const metadata = snapshot.metadata || {};
  const review = metadata.review;
  return <><Card className="strategy-card"><CardTitle>{title} <Label color={metadata.recovered ? "grey" : "blue"}>{metadata.recovered ? "Recovered" : "Snapshot"}</Label></CardTitle><CardBody><div className="strategy-markdown"><MarkdownContent markdown={typeof snapshot.content === "string" ? snapshot.content : JSON.stringify(snapshot.content, null, 2)} /></div><small className="assessment-source">Captured {snapshot.captured_at} · {snapshot.id}</small></CardBody></Card>{review && (snapshot.stage === "signoff" ? <Card><CardTitle>Sign-off evidence</CardTitle><CardBody><p className="helper">{review.summary || "Strategy signed off."}</p><Label color="green">{review.status || "Signed off"}</Label></CardBody></Card> : <Card><CardTitle>Review evidence</CardTitle><CardBody><StrategyReviewResults review={review} /></CardBody></Card>)}</>;
}

function InputPanel({ feature, mode, lifecycleStep, stratView, artifactSnapshot, onAction, onAssess, busy, targetVersions, smeInput, setSmeInput }) {
  const [title, setTitle] = useState(feature.title);
  const [rfeInput, setRfeInput] = useState({ ...feature.rfe.input });
  const [targetVersion, setTargetVersion] = useState(feature.rfe.target_version || "");
  const [targetVersionOpen, setTargetVersionOpen] = useState(false);
  const [productDocumentationRequired, setProductDocumentationRequired] = useState(feature.rfe.product_documentation_required || "");
  const [productDocumentationOpen, setProductDocumentationOpen] = useState(false);
  const assessmentRunning = feature.rfe.assessment?.status === "running";
  const preview = feature.rfe.preview;
  const preparationRunning = preview?.status === "running";
  useEffect(() => { setTitle(feature.title); setRfeInput({ ...feature.rfe.input }); setTargetVersion(feature.rfe.target_version || ""); setProductDocumentationRequired(feature.rfe.product_documentation_required || ""); }, [feature]);
  if (mode === "epic") return <EpicResults feature={feature} onAction={onAction} busy={busy} />;
  if (mode === "strat") {
    const strat = feature.strat || {};
    const savedSmeInput = strat.sme_input || extractSmeInput(strat.strategy_markdown);
    const smeLifecycleSelected = lifecycleStep?.label === "SME input (human/local)";
    const phaseRunning = ["creation", "refine", "review", "jira_review", "push", "signoff"].some((phase) => strat[phase]?.status === "running");
    const reviewStatus = strat.review?.status;
    const reviewPassed = strat.review?.pass === true && !strat.review?.stale;
    const initialReviewReady = !strat.sme_input && ["STRAT initial refinement complete", "STRAT refined"].includes(strat.state) && (strat.refine?.status === "ready" || Boolean(strat.strategy_markdown)) && !["passed", "needs_revision"].includes(reviewStatus) && !phaseRunning;
    const smeInputStage = ["Needs SME input", "STRAT needs SME input"].includes(strat.state) && ["passed", "needs_revision"].includes(reviewStatus) && !strat.sme_input && !phaseRunning;
    const refinementStage = Boolean(strat.sme_input) && ["STRAT input saved", "Needs refinement", "STRAT refinement cancelled", "STRAT refinement complete", "STRAT refined", "STRAT review failed"].includes(feature.state) && !phaseRunning;
    const canReview = !phaseRunning && strat.refine?.status === "ready" && ["STRAT initial refinement complete", "STRAT refinement complete", "STRAT refined", "STRAT review failed"].includes(strat.state) && (!["passed", "needs_revision"].includes(reviewStatus) || strat.review?.stale);
    const canRefine = !phaseRunning && Boolean(strat.sme_input) && ["STRAT input saved", "Needs refinement", "STRAT refinement cancelled"].includes(feature.state);
    const pushSubmitted = strat.push?.status === "submitted" && ["Awaiting Jira review", "Ready for sign-off", "STRAT ready for sign-off", "Feature ready", "STRAT feature-ready"].includes(strat.state);
    const canPush = Boolean(strat.sme_input) && strat.state === "Ready to push to Jira" && reviewPassed && ["strat-creator-needs-attention", "strat-creator-rubric-pass"].includes(strat.ci_label) && !pushSubmitted;
    // The CI re-evaluation is skipped when the push carried the SME review's verdict.
    const finalReview = strat.jira_review || (strat.verdict?.source === "sme-review" ? strat.review : null);
    const finalReviewPassed = finalReview?.pass === true && !finalReview?.stale;
    const canSignoff = finalReviewPassed && strat.ci_label === "strat-creator-rubric-pass" && pushSubmitted && ["Ready for sign-off", "STRAT ready for sign-off"].includes(strat.state);
    const canJiraReview = !phaseRunning && strat.push?.status === "submitted" && ["Awaiting Jira review", "Jira review", "STRAT awaiting Jira review", "STRAT Jira review failed"].includes(strat.state);
    const showActions = smeLifecycleSelected || initialReviewReady || smeInputStage || refinementStage || canReview || canPush || canJiraReview || canSignoff;
    const showSmeForm = smeLifecycleSelected || smeInputStage || refinementStage;
    const smeInputDirty = smeInput.trim() !== savedSmeInput.trim();
    const smeClosed = SME_INPUT_CLOSED_STATES.has(strat.state);
    const refineButtonLabel = strat.sme_input ? "Refine strategy (human/local)" : "Run initial refinement (CI simulation)";
    const reviewButtonLabel = strat.sme_input ? "Review strategy (human/local)" : "Run initial CI review (push → review)";
    const ciSimulationAction = canJiraReview || (!showSmeForm && !strat.sme_input);
    const strategyLabel = reviewPassed ? "Reviewed" : strat.refine?.status === "ready" ? "Refined" : strat.strategy_markdown ? "Available" : "Preparing";
    const strategyCard = <Card className="strategy-card"><CardTitle>Generated strategy <Label color={reviewPassed ? "green" : "orange"}>{strategyLabel}</Label></CardTitle><CardBody>{strat.strategy_markdown ? <div className="strategy-markdown"><MarkdownContent markdown={strat.strategy_markdown} /></div> : <p className="helper">The strategy will appear after the initial refinement completes.</p>}</CardBody></Card>;
    const actionCard = showActions && <Card><CardTitle>{showSmeForm ? "Staff Engineer / SME Input" : initialReviewReady ? "Initial CI review" : canJiraReview ? "CI re-evaluation" : "STRAT workflow action"} {showSmeForm ? <Label color="orange">Human-owned</Label> : ciSimulationAction && <Label color="blue">CI simulation</Label>}</CardTitle><CardBody>{showSmeForm ? <><p className="helper">{smeClosed ? SME_INPUT_CLOSED_NOTE : savedSmeInput ? "Update the SME guidance as needed. Save the revised input, then rerun refinement and review." : "Add constraints, architecture context, or risks. Save input, then refine the strategy before reviewing it again."}</p><TextArea value={smeInput} onChange={(_, value) => setSmeInput(value)} readOnlyVariant={smeClosed ? "default" : undefined} rows={8} placeholder="What should the generated strategy account for?" /></> : <p className="helper">{canPush ? "This review passed. Pushing writes the reviewed strategy to Jira and publishes this review as its rubric verdict, so it goes straight to sign-off. CI re-evaluation runs only if the strategy changes after review." : canJiraReview ? "Refresh the Jira strategy, run CI strategy-refine, push the refined strategy, then run CI strategy-review." : initialReviewReady ? "Push the refined strategy to Jira, then run the initial CI strategy-review." : ciSimulationAction ? "Run the artifact-mode skill that simulates the automated CI stage." : "The refinement is complete. Run the review before continuing."}</p>}<div className="panel-actions">{showSmeForm && !smeClosed && <Button variant="secondary" onClick={() => onAction("save_sme_input", { sme_input: smeInput })} isDisabled={!smeInput.trim() || !smeInputDirty || busy || assessmentRunning || phaseRunning}>{actionLabels.save_sme_input}</Button>}{showSmeForm && !smeClosed && <Button variant="primary" isLoading={strat.refine?.status === "running"} onClick={() => onAction("refine_strat")} isDisabled={!strat.sme_input || smeInputDirty || busy || assessmentRunning || phaseRunning || !canRefine}>{refineButtonLabel}</Button>}{canReview && <Button variant="secondary" onClick={() => onAction("review_strat")} isDisabled={busy}>{reviewButtonLabel}</Button>}{canJiraReview && <Button variant="primary" isLoading={strat.jira_review?.status === "running"} onClick={() => onAction("jira_review")} isDisabled={busy || phaseRunning}>{actionLabels.jira_review}</Button>}{canPush && <Button variant="secondary" isLoading={strat.push?.status === "running"} onClick={() => onAction("push_strat")} isDisabled={busy || phaseRunning}>{actionLabels.push_strat}</Button>}{canSignoff && <Button variant="primary" isLoading={strat.signoff?.status === "running"} onClick={() => onAction("signoff_strat")} isDisabled={busy || phaseRunning}>{actionLabels.signoff_strat}</Button>}</div></CardBody></Card>;
    if (stratView === "initial") return <StrategySnapshotView title="Initial strategy" snapshot={artifactSnapshot} emptyMessage="The original RFE-derived strategy was not retained for this feature." />;
    if (stratView === "initial-reviewed") return <StrategySnapshotView title="Refined & reviewed strategy" snapshot={artifactSnapshot} emptyMessage="This feature predates initial refinement snapshots. A later strategy cannot safely stand in for it." />;
    if (stratView === "re-refined") return <><StrategySnapshotView title="Re-refined & re-reviewed strategy" snapshot={artifactSnapshot} emptyMessage="No post-SME refinement and review snapshot is available yet." />{actionCard}</>;
    if (stratView === "signoff") return <><StrategySnapshotView title="Signed-off strategy" snapshot={artifactSnapshot} emptyMessage="The strategy has not been signed off yet." />{actionCard}</>;
    return <>{actionCard}{strategyCard}</>;
  }
  if (lifecycleStep?.label === "RFE quality gate (CI)") return <RfeQualityGate feature={feature} onAction={onAction} busy={busy} />;
  if (lifecycleStep?.label === "Create and submit RFE (human/local)" && feature.rfe.state === "Submitted") return <RfeMarkdownDocument feature={feature} />;
  if (feature.rfe.state === "Submitted") {
    const rubricPass = feature.rfe.labels?.includes("rfe-creator-autofix-rubric-pass");
    const documentationSelected = ["True", "False"].includes(productDocumentationRequired);
    const approvalComplete = Boolean(feature.rfe.target_version && ["True", "False"].includes(feature.rfe.product_documentation_required) && rubricPass);
    const stratCreationRunning = feature.strat?.creation?.status === "running";
    const stratExists = Boolean(feature.strat?.key);
    const gatePasses = Boolean(feature.rfe.target_version && documentationSelected && rubricPass);
    return <Card><CardTitle>Feature request approval <Label color="orange">Workflow gate</Label></CardTitle><CardBody><p className="helper">Choose the target release and whether product documentation is required. Approval also requires the RFE rubric-pass label.</p><Form><FormGroup label="Target Version" isRequired fieldId="target-version"><Select className="target-version-select" id="target-version" toggle={(toggleRef) => <MenuToggle ref={toggleRef} onClick={() => setTargetVersionOpen((open) => !open)} isExpanded={targetVersionOpen}>{targetVersion || "Choose a Target Version"}</MenuToggle>} isOpen={targetVersionOpen} onOpenChange={setTargetVersionOpen} selected={targetVersion} onSelect={(_, value) => { setTargetVersion(value); setTargetVersionOpen(false); }}>{targetVersions.map((option) => <SelectOption key={option} value={option} />)}</Select></FormGroup><FormGroup label="Product Documentation Required" isRequired fieldId="product-documentation-required"><Select className="target-version-select" id="product-documentation-required" toggle={(toggleRef) => <MenuToggle ref={toggleRef} onClick={() => setProductDocumentationOpen((open) => !open)} isExpanded={productDocumentationOpen}>{productDocumentationRequired || "Choose True or False"}</MenuToggle>} isOpen={productDocumentationOpen} onOpenChange={setProductDocumentationOpen} selected={productDocumentationRequired} onSelect={(_, value) => { setProductDocumentationRequired(value); setProductDocumentationOpen(false); }}><SelectOption value="True" /><SelectOption value="False" /></Select></FormGroup></Form><div className="gate-checks"><div className={feature.rfe.target_version ? "gate-check pass" : "gate-check"}><span>{feature.rfe.target_version ? "✓" : "○"}</span><div><strong>Target Version</strong><small>{feature.rfe.target_version || "Required for STRAT discovery"}</small></div></div><div className={documentationSelected ? "gate-check pass" : "gate-check"}><span>{documentationSelected ? "✓" : "○"}</span><div><strong>Product Documentation Required</strong><small>{productDocumentationRequired || "Required before STRAT discovery"}</small></div></div><div className={rubricPass ? "gate-check pass" : "gate-check"}><span>{rubricPass ? "✓" : "○"}</span><div><strong>RFE rubric pass</strong><small>{rubricPass ? "rfe-creator-autofix-rubric-pass" : "Waiting for quality gate"}</small></div></div></div><div className="panel-actions"><Button variant="primary" onClick={() => onAction("set_target_version", { target_version: targetVersion, product_documentation_required: productDocumentationRequired })} isDisabled={!targetVersion || !documentationSelected || busy || approvalComplete}>{actionLabels.set_target_version}</Button>{approvalComplete && <Button variant="secondary" isLoading={stratCreationRunning} onClick={() => onAction("clone_strat")} isDisabled={busy || stratCreationRunning || stratExists}>{stratExists ? "STRAT already created" : actionLabels.clone_strat}</Button>}</div></CardBody></Card>;
  }
  if (preview?.markdown && ["ready", "stale"].includes(preview.status)) return <MarkdownEditor preview={preview} onAction={onAction} busy={busy || assessmentRunning || preparationRunning} />;
  const update = (key) => (_, value) => setRfeInput((current) => ({ ...current, [key]: value }));
  const rfeAction = ["Draft", "Review"].includes(feature.rfe.state) ? "run_review" : feature.rfe.state === "Approved" ? "prepare_rfe" : "clone_strat";
  const rfeDirty = title.trim() !== feature.title || Object.keys({ ...feature.rfe.input, ...rfeInput }).some((key) => (rfeInput[key] || "") !== (feature.rfe.input[key] || ""));
  return <Card><CardTitle>Business intent <Label color="orange">Human-owned</Label></CardTitle><CardBody><Form><FormGroup label="RFE title" isRequired fieldId="rfe-title"><TextInput id="rfe-title" isRequired value={title} onChange={(_, value) => setTitle(value)} /></FormGroup><FormGroup label="User problem" fieldId="problem"><TextArea id="problem" value={rfeInput.problem || ""} onChange={update("problem")} rows={4} /></FormGroup><FormGroup label="Affected customers" fieldId="customers"><TextInput id="customers" value={rfeInput.customers || ""} onChange={update("customers")} /></FormGroup><FormGroup label="Business justification" fieldId="justification"><TextArea id="justification" value={rfeInput.justification || ""} onChange={update("justification")} /></FormGroup><FormGroup label="Success criteria" fieldId="success"><TextArea id="success" value={rfeInput.success || ""} onChange={update("success")} /></FormGroup></Form><div className="panel-actions"><Button variant="secondary" onClick={() => onAction("confirm_intent", { title, rfe_input: rfeInput })} isDisabled={busy || assessmentRunning || preparationRunning || !rfeDirty || !title.trim()}>{actionLabels.confirm_intent}</Button><Button variant="primary" isLoading={preparationRunning} onClick={() => rfeAction === "run_review" ? onAssess({ rfe_input: rfeInput }) : onAction(rfeAction, { rfe_input: rfeInput })} isDisabled={busy || assessmentRunning || preparationRunning || rfeDirty}>{actionLabels[rfeAction]}</Button></div></CardBody></Card>;
}

function lifecycleMode(step) {
  if (/epic/i.test(step?.label || "")) return "epic";
  if (/STRAT|SME input|CI re-evaluation|Sign off/.test(step?.label || "")) return "strat";
  return "rfe";
}

const lifecycleTabLabels = {
  "Create and submit RFE (human/local)": "Intent & submission",
  "RFE quality gate (CI)": "Quality gate",
  "Approval (human)": "Approval",
  "Create initial STRAT (CI)": "Initial strategy",
  "SME input (human/local)": "SME input",
  "CI re-evaluation: refine → review": "CI re-evaluation",
  "Sign off STRAT (human)": "Sign-off",
  "Create epics (CI)": "Epic creation",
};

// STRAT states in which SME input is closed; mirrors SME_INPUT_CLOSED_STATES in
// src/backend/main.py. A failed CI re-evaluation reopens it.
const SME_INPUT_CLOSED_STATES = new Set(["Awaiting Jira review", "Jira review", "STRAT awaiting Jira review", "Ready for sign-off", "STRAT ready for sign-off", "Feature ready", "STRAT feature-ready", "EPIC decomposition running", "EPIC decomposition failed", "Epics submitted"]);
const SME_INPUT_CLOSED_NOTE = "SME input is closed: the strategy has been pushed to Jira for review, signed off or decomposed into epics.";

const JIRA_SYNC_STATES = {
  in_sync: { text: "In sync with Jira", color: "green" },
  jira_changed: { text: "Jira changed", color: "orange" },
  local_changed: { text: "Local changes not pushed", color: "blue" },
  both_changed: { text: "Jira and local both changed", color: "red" },
  unknown: { text: "Jira sync unknown", color: "grey" },
};

const formatSyncTime = (value) => {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleString() : "an unknown time";
};

// Whether the STRAT's Jira copy and the local strategy have changed since the
// last point frontdoor pushed or pulled it, and whether Jira holds the review
// verdict frontdoor records. Computed by the backend's background Jira read;
// the Sync action reconciles (see _sync_with_jira in the backend).
function JiraSyncBadge({ featureId, strat, busy, onSync }) {
  const [compare, setCompare] = useState(null);
  const [compareError, setCompareError] = useState("");
  const [popoverOpen, setPopoverOpen] = useState(false);
  const sync = strat?.jira_sync;
  if (!strat?.key || !sync) return null;
  const state = JIRA_SYNC_STATES[sync.status] || JIRA_SYNC_STATES.unknown;
  const since = `${sync.baseline_reason || "the last sync"} (${formatSyncTime(sync.baseline_at)})`;
  const explanation = {
    in_sync: `Neither Jira's copy of ${strat.key} nor the local strategy has changed since ${since}.`,
    jira_changed: `${strat.key} was edited in Jira after ${since}. The local strategy and any review verdict do not cover those edits. Sync pulls them in.`,
    local_changed: `The local strategy has changes since ${since} that are not in Jira yet. Push the strategy to send them.`,
    both_changed: `Jira's copy of ${strat.key} and the local strategy have both changed since ${since}. Compare them and choose which to keep.`,
    unknown: sync.detail || `${strat.key} could not be read from Jira.`,
  }[sync.status] || sync.detail || "";
  const verdict = sync.verdict;
  const verdictText = verdict && `Frontdoor records ${verdict.frontdoor}, but Jira has ${verdict.jira?.length ? verdict.jira.join(" and ") : "no verdict label"}. Later steps check Jira's label; Sync takes it.`;
  const openCompare = async () => {
    setPopoverOpen(false); setCompareError(""); setCompare({ loading: true });
    try { setCompare(await api(`/api/features/${featureId}/jira-strategy`)); }
    catch (err) { setCompare(null); setCompareError(err.message); }
  };
  const resolve = async (resolution) => { setCompare(null); await onSync(resolution); };
  const needsAction = ["jira_changed", "unknown"].includes(sync.status) || Boolean(verdict);
  const actions = <div className="jira-sync-actions">
    {sync.status === "both_changed"
      ? <Button size="sm" variant="primary" onClick={openCompare} isDisabled={busy}>Compare versions</Button>
      : <Button size="sm" variant={needsAction ? "primary" : "secondary"} onClick={() => onSync("")} isDisabled={busy} isLoading={busy}>{needsAction ? "Sync with Jira" : "Check Jira now"}</Button>}
  </div>;
  const body = <div className="jira-sync-popover"><p>{explanation}</p>{sync.adopted && <p className="helper">Tracking started then; changes made before it are not known.</p>}{verdictText && <p><strong>Verdict differs.</strong> {verdictText}</p>}{compareError && <p className="jira-sync-error">{compareError}</p>}{actions}</div>;
  return <>
    <Popover headerContent={`${strat.key} and Jira`} bodyContent={body} position="bottom" isVisible={popoverOpen} shouldOpen={() => setPopoverOpen(true)} shouldClose={() => setPopoverOpen(false)}><button type="button" className="jira-sync-badge" aria-label={`Jira sync: ${state.text}${verdict ? "; verdict differs" : ""}`}><Label color={state.color} isCompact>{state.text}</Label>{verdict && <Label color="red" isCompact>Verdict differs</Label>}</button></Popover>
    <Modal variant="large" isOpen={Boolean(compare)} onClose={() => setCompare(null)} aria-labelledby="jira-compare-title" className="jira-compare-modal">
      <ModalHeader title={`${strat.key}: local strategy and Jira`} labelId="jira-compare-title" description="Both changed since the last sync. Keeping Jira's version pulls it into the local workspace (the local text is kept in the STRAT snapshots). Keeping the local version means the next push replaces Jira's edits." />
      <ModalBody>{compare?.loading ? <Spinner size="lg" /> : compare && <div className="jira-compare-grid"><section><h3>Local strategy</h3><pre>{compare.local || "(no local strategy file)"}</pre></section><section><h3>Jira</h3><pre>{compare.jira || "(empty)"}</pre></section></div>}</ModalBody>
      <ModalFooter><Button variant="primary" onClick={() => resolve("keep_jira")} isDisabled={busy || compare?.loading}>Keep Jira's version</Button><Button variant="secondary" onClick={() => resolve("keep_local")} isDisabled={busy || compare?.loading}>Keep local version</Button><Button variant="link" onClick={() => setCompare(null)}>Cancel</Button></ModalFooter>
    </Modal>
  </>;
}

const stratArtifactTabs = [
  { key: "initial", label: "Initial strategy", workflowLabel: "Create initial STRAT (CI)" },
  { key: "initial-reviewed", label: "Refined & reviewed", workflowLabel: "Create initial STRAT (CI)" },
  { key: "sme", label: "SME input", workflowLabel: "SME input (human/local)" },
  { key: "re-refined", label: "Re-refined & re-reviewed", workflowLabel: "CI re-evaluation: refine → review" },
  { key: "signoff", label: "Sign-off", workflowLabel: "Sign off STRAT (human)" },
];

function stratViewForWorkflowLabel(label) {
  if (label === "SME input (human/local)") return "sme";
  if (label === "CI re-evaluation: refine → review") return "re-refined";
  if (label === "Sign off STRAT (human)") return "signoff";
  return "initial";
}

function Workspace({ feature, onBack, onRefresh, onDelete, initialMode, initialStage, initialView, onModeChange, targetVersions }) {
  const [mode, setMode] = useState(initialMode || feature.mode);
  const [stratView, setStratView] = useState("initial");
  // The SME input has two views: the default form and the full-page editor.
  const [smeView, setSmeView] = useState(initialView === "editor" ? "editor" : "form");
  const savedSmeInput = feature.strat?.sme_input || extractSmeInput(feature.strat?.strategy_markdown);
  // Shared by both views; kept across polling refreshes, reset when the saved input changes.
  const [smeDraft, setSmeDraft] = useState(savedSmeInput);
  useEffect(() => setSmeDraft(savedSmeInput), [feature.id, savedSmeInput]);
  useEffect(() => setSmeView(initialView === "editor" ? "editor" : "form"), [feature.id, initialView]);
  const [snapshotEntries, setSnapshotEntries] = useState([]);
  const [artifactSnapshot, setArtifactSnapshot] = useState(null);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const requestedStage = initialStage == null || initialStage === "" ? null : Number(initialStage);
  const normalizedStage = Number.isInteger(requestedStage) ? requestedStage : null;
  const [selectedLifecycleIndex, setSelectedLifecycleIndex] = useState(normalizedStage);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const workflowSteps = feature.workflow || [];
  const defaultLifecycleIndex = useMemo(() => {
    const activeIndex = workflowSteps.findIndex((step) => step.state === "active");
    if (activeIndex >= 0) return activeIndex;
    const waitingIndex = workflowSteps.findIndex((step) => step.state === "waiting");
    return waitingIndex >= 0 ? waitingIndex : 0;
  }, [feature.workflow]);
  const currentLifecycleIndex = selectedLifecycleIndex == null ? defaultLifecycleIndex : selectedLifecycleIndex;
  const currentLifecycleStep = workflowSteps[currentLifecycleIndex];
  const lifecycleTabs = workflowSteps.map((step, index) => ({ step, index })).filter(({ step }) => lifecycleMode(step) === mode);
  useEffect(() => setMode(initialMode || feature.mode), [feature.id, feature.mode, initialMode]);
  useEffect(() => {
    let cancelled = false;
    api(`/api/features/${encodeURIComponent(feature.id)}/snapshots?lifecycle=strat`).then((entries) => { if (!cancelled) setSnapshotEntries(entries); }).catch(() => { if (!cancelled) setSnapshotEntries([]); });
    return () => { cancelled = true; };
  }, [feature.id]);
  useEffect(() => {
    if (mode !== "strat" || stratView === "sme") { setArtifactSnapshot(null); return undefined; }
    const preferredStages = stratView === "initial" ? ["initial-strategy"] : stratView === "initial-reviewed" ? ["initial-refined-reviewed"] : stratView === "re-refined" ? ["ci-re-evaluation", "sme-refined-reviewed"] : ["signoff"];
    // Prefer a snapshot captured when the step ran over one recovered later.
    const latest = (stage, captured) => [...snapshotEntries].reverse().find((candidate) => candidate.stage === stage && (!captured || !candidate.metadata?.recovered));
    const entry = preferredStages.map((stage) => latest(stage, true) || latest(stage, false)).find(Boolean);
    if (!entry) { setArtifactSnapshot(null); return undefined; }
    let cancelled = false;
    setArtifactSnapshot(null);
    api(`/api/features/${encodeURIComponent(feature.id)}/snapshots/${encodeURIComponent(entry.id)}`).then((snapshot) => { if (!cancelled) setArtifactSnapshot(snapshot); }).catch(() => { if (!cancelled) setArtifactSnapshot(null); });
    return () => { cancelled = true; };
  }, [feature.id, mode, stratView, snapshotEntries]);
  useEffect(() => {
    setSelectedLifecycleIndex(normalizedStage);
    const routedStep = workflowSteps[normalizedStage];
    if (routedStep && lifecycleMode(routedStep) === "strat") setStratView(stratViewForWorkflowLabel(routedStep.label));
  }, [feature.id, normalizedStage]);
  const runAction = async (action, payload = {}) => {
    setBusy(true); setError("");
    try { await onRefresh(feature.id, action, payload); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };
  const runAssessment = async (payload = {}) => {
    setBusy(true); setError("");
    try { await onRefresh(feature.id, "__assess__", payload); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  };
  const canStrat = Boolean(feature.strat?.key);
  const canDelete = feature.id.startsWith("feature-") && feature.rfe.state !== "Submitted";
  const processRunning = feature.rfe.assessment?.status === "running" || feature.rfe.preview?.status === "running" || feature.rfe.preview?.review?.status === "running" || feature.rfe.preview?.submission?.status === "running" || feature.rfe.quality_gate?.status === "running" || feature.epics?.status === "running" || ["creation", "refine", "review", "jira_review", "push", "signoff"].some((phase) => feature.strat?.[phase]?.status === "running");
  const handleDelete = async () => {
    if (!window.confirm(`Delete ${feature.title}? This removes the local WIP workspace and cannot be undone.`)) return;
    setBusy(true); setError("");
    try { await onDelete(feature.id); }
    catch (err) { setError(err.message); setBusy(false); }
  };
  const currentAction = feature.next_action === "Run RFE quality gate (CI)" ? "run_rfe_quality_gate" : ["Create epics (CI)", "Retry epic creation (CI)"].includes(feature.next_action) ? "run_epic_decomposition" : ["Push to Jira for review", "Push for CI review"].includes(feature.next_action) ? "push_ci" : ["Await Jira review", "Run Jira review (CI)", "Run CI re-evaluation (refine → review)"].includes(feature.next_action) ? "jira_review" : feature.next_action === "Review strategy" ? "review_strat" : feature.next_action === "Review RFE" ? "review_rfe" : ["Assess RFE", "Run RFE assessment"].includes(feature.next_action) ? "run_review" : null;
  const assessmentStatus = feature.rfe.assessment?.status;
  const preparationStatus = feature.rfe.preview?.status;
  const reviewStatus = feature.rfe.preview?.review?.status;
  const submissionStatus = feature.rfe.preview?.submission?.status;
  const qualityGateStatus = feature.rfe.quality_gate?.status;
  const stratCreationStatus = feature.strat?.creation?.status;
  const stratRefineStatus = feature.strat?.refine?.status;
  const stratReviewStatus = feature.strat?.review?.status;
  const stratPushStatus = feature.strat?.push?.status;
  const stratSignoffStatus = feature.strat?.signoff?.status;
  const epicStatus = feature.epics?.status;
  const retryAction = qualityGateStatus === "error" || qualityGateStatus === "needs_attention" ? "run_rfe_quality_gate"
    : assessmentStatus === "error" ? "run_review"
    : preparationStatus === "error" ? "prepare_rfe"
    : reviewStatus === "error" ? "review_rfe"
    : submissionStatus === "error" ? "submit_rfe"
    : stratCreationStatus === "error" ? "clone_strat"
    : stratRefineStatus === "error" ? "refine_strat"
    : stratReviewStatus === "error" ? "review_strat"
    : feature.strat?.jira_review?.status === "error" ? "jira_review"
    : stratPushStatus === "error" ? "push_strat"
    : stratSignoffStatus === "error" ? "signoff_strat"
    : ["error", "cancelled"].includes(epicStatus) ? "run_epic_decomposition"
    : null;
  const retryLabel = retryAction === "review_strat" && !feature.strat?.sme_input
    ? "Retry initial CI review (push → review)"
    : retryAction === "refine_strat" && !feature.strat?.sme_input
      ? "Retry initial STRAT refinement"
      : retryLabels[retryAction];
  const displayedAction = retryAction || currentAction;
  const handleDisplayedAction = () => displayedAction === "run_review" ? runAssessment({ rfe_input: feature.rfe.input }) : runAction(displayedAction);
  const selectMode = (key) => {
    if (key === "strat" && !canStrat) {
      setError("This feature must have an approved RFE before it can be cloned into STRAT.");
      return;
    }
    setError("");
    setMode(key);
    setSmeView("form");
    if (key === "strat") setStratView("initial");
    const defaultLabel = key === "strat" ? "Create initial STRAT (CI)" : key === "epic" ? "Create epics (CI)" : "Create and submit RFE (human/local)";
    const index = workflowSteps.findIndex((step) => step.label === defaultLabel);
    setSelectedLifecycleIndex(index >= 0 ? index : null);
    onModeChange?.(key, index >= 0 ? index : null);
  };
  const selectLifecycleStep = (index) => {
    const step = workflowSteps[index];
    if (!step) return;
    const nextMode = lifecycleMode(step);
    if (nextMode === "strat" && !canStrat) return;
    setSelectedLifecycleIndex(index);
    setError("");
    setMode(nextMode);
    setSmeView("form");
    if (nextMode === "strat") setStratView(stratViewForWorkflowLabel(step.label));
    onModeChange?.(nextMode, index);
  };
  const selectStratView = (key) => {
    const tab = stratArtifactTabs.find((candidate) => candidate.key === key);
    if (!tab) return;
    setStratView(key);
    const index = workflowSteps.findIndex((step) => step.label === tab.workflowLabel);
    if (index >= 0) selectLifecycleStep(index);
    setStratView(key);
  };
  const switchSmeView = (view) => {
    setSmeView(view);
    onModeChange?.(mode, currentLifecycleIndex, view === "editor" ? "editor" : null);
  };
  const smeEditorActive = mode === "strat" && stratView === "sme" && smeView === "editor";
  const stratPhaseRunning = ["creation", "refine", "review", "jira_review", "push", "signoff"].some((phase) => feature.strat?.[phase]?.status === "running");
  const smeClosed = SME_INPUT_CLOSED_STATES.has(feature.strat?.state);
  const smeCanSave = !busy && !stratPhaseRunning && feature.rfe.assessment?.status !== "running";
  const smeCanRefine = !busy && !stratPhaseRunning && Boolean(feature.strat?.sme_input) && ["STRAT input saved", "Needs refinement", "STRAT refinement cancelled"].includes(feature.state);
  const refineFromEditor = async () => {
    await runAction("refine_strat");
    // The refinement log and results live in the form view's inspector.
    switchSmeView("form");
  };
  useEffect(() => {
    if (assessmentStatus !== "running") return undefined;
    const timer = window.setInterval(() => onRefresh(feature.id, "__assess_poll__").catch(() => {}), 700);
    return () => window.clearInterval(timer);
  }, [feature.id, assessmentStatus]);
  useEffect(() => {
    if (preparationStatus !== "running") return undefined;
    const timer = window.setInterval(() => onRefresh(feature.id, "__prepare_poll__").catch(() => {}), 700);
    return () => window.clearInterval(timer);
  }, [feature.id, preparationStatus]);
  useEffect(() => {
    if (reviewStatus !== "running") return undefined;
    const timer = window.setInterval(() => onRefresh(feature.id, "__review_poll__").catch(() => {}), 700);
    return () => window.clearInterval(timer);
  }, [feature.id, reviewStatus]);
  useEffect(() => {
    if (submissionStatus !== "running") return undefined;
    const timer = window.setInterval(() => onRefresh(feature.id, "__submit_poll__").catch(() => {}), 700);
    return () => window.clearInterval(timer);
  }, [feature.id, submissionStatus]);
  useEffect(() => {
    if (qualityGateStatus !== "running") return undefined;
    const timer = window.setInterval(() => onRefresh(feature.id, "__rfe_quality_poll__").catch(() => {}), 700);
    return () => window.clearInterval(timer);
  }, [feature.id, qualityGateStatus]);
  useEffect(() => {
    if (epicStatus !== "running") return undefined;
    const timer = window.setInterval(() => onRefresh(feature.id, "__epic_poll__").catch(() => {}), 700);
    return () => window.clearInterval(timer);
  }, [feature.id, epicStatus]);
  useEffect(() => {
    if (![stratCreationStatus, stratRefineStatus, stratReviewStatus, feature.strat?.jira_review?.status, stratPushStatus, stratSignoffStatus].includes("running")) return undefined;
    const timer = window.setInterval(() => onRefresh(feature.id, "__strat_poll__").catch(() => {}), 700);
    return () => window.clearInterval(timer);
  }, [feature.id, stratCreationStatus, stratRefineStatus, stratReviewStatus, feature.strat?.jira_review?.status, stratPushStatus, stratSignoffStatus]);
  return (
    <PageSection className={`workspace-page ${mode === "strat" ? "strat-workspace-page" : ""}`}>
      <nav className="breadcrumbs" aria-label="Breadcrumb"><Button variant="link" onClick={onBack}>Features</Button><span>/</span><span aria-current="page">{feature.title}</span></nav>
      <div className="workspace-heading">
        <div><Title headingLevel="h1">{feature.title}</Title><p className="workspace-summary" title={feature.description}>{compactDescription(feature.description, 260)}</p></div>
        <div className="workspace-heading-actions"><div><Label color={stateVariant(feature.state)}>{feature.state}</Label><p className="ticket-line">{feature.rfe.key} {feature.strat?.key && ` · ${feature.strat.key}`}</p><JiraSyncBadge featureId={feature.id} strat={feature.strat} busy={busy || processRunning} onSync={(resolution) => runAction("sync_jira", resolution ? { resolution } : {})} /></div>{processRunning && <Button variant="warning" onClick={() => runAction("cancel_process")} isDisabled={busy}>{actionLabels.cancel_process}</Button>}{canDelete && <Button variant="danger" onClick={handleDelete} isDisabled={busy}>Delete feature</Button>}</div>
      </div>
      <div className={`workspace-grid feature-workspace-grid${smeEditorActive ? " is-full-editor" : ""}`}>
        {!smeEditorActive && <aside>
          <Card><CardTitle>Lifecycle</CardTitle><CardBody><Workflow steps={workflowSteps} selectedIndex={currentLifecycleIndex} onSelect={selectLifecycleStep} /></CardBody></Card>
          <Card className="next-action-card"><CardTitle>Next action</CardTitle><CardBody><div className="next-action-content"><strong>{feature.next_action}</strong>{displayedAction && displayedAction !== "jira_review" && <Button className="next-action" variant="primary" onClick={handleDisplayedAction} isDisabled={busy}>{retryAction ? retryLabel : actionLabels[currentAction]}</Button>}</div></CardBody></Card>
        </aside>}
        <section className="workspace-content">
          <Tabs activeKey={mode} onSelect={(_, key) => selectMode(key)}><Tab eventKey="rfe" title="RFE · product intent" /><Tab eventKey="strat" title="STRAT · refinement" isDisabled={!canStrat} /><Tab eventKey="epic" title="EPICs · decomposition" isDisabled={!canStrat} /></Tabs>
          {mode === "strat" ? <div className="lifecycle-subtabs-row"><Tabs className="lifecycle-subtabs" activeKey={stratView} onSelect={(_, key) => selectStratView(key)} aria-label="STRAT artifact history">{stratArtifactTabs.map((tab) => <Tab eventKey={tab.key} key={tab.key} title={tab.label} />)}</Tabs>{stratView === "sme" && <div className="sme-view-switch"><ToggleGroup isCompact aria-label="SME input view"><ToggleGroupItem text="Form" buttonId="sme-view-form" isSelected={smeView === "form"} onChange={() => switchSmeView("form")} /><ToggleGroupItem text="Full editor" buttonId="sme-view-editor" isSelected={smeView === "editor"} onChange={() => switchSmeView("editor")} /></ToggleGroup></div>}</div> : <Tabs className="lifecycle-subtabs" activeKey={currentLifecycleIndex} onSelect={(_, index) => selectLifecycleStep(Number(index))} aria-label={`${mode.toUpperCase()} lifecycle steps`}>{lifecycleTabs.map(({ step, index }) => <Tab eventKey={index} key={step.label} title={lifecycleTabLabels[step.label] || step.label} />)}</Tabs>}
          {error && <Alert variant="danger" title={error} isInline className="workspace-alert" />}
          {smeEditorActive ? <SmeEditor strategyKey={feature.strat?.key} strategyMarkdown={feature.strat?.strategy_markdown} draft={smeDraft} onDraftChange={setSmeDraft} savedInput={savedSmeInput} onSave={() => runAction("save_sme_input", { sme_input: smeDraft })} onRefine={refineFromEditor} canSave={smeCanSave} canRefine={smeCanRefine} saving={busy} refining={feature.strat?.refine?.status === "running"} refineLabel="Refine strategy (human/local)" closedNote={smeClosed ? SME_INPUT_CLOSED_NOTE : ""} /> : <div className="workspace-content-grid">
            <main><InputPanel feature={feature} mode={mode} lifecycleStep={currentLifecycleStep} stratView={stratView} artifactSnapshot={artifactSnapshot} onAction={runAction} onAssess={runAssessment} busy={busy} targetVersions={targetVersions} smeInput={smeDraft} setSmeInput={setSmeDraft} />{mode === "rfe" && currentLifecycleStep?.label === "Create and submit RFE (human/local)" && <RfePreview preview={feature.rfe.preview} />}</main>
            <aside id={`workspace-inspector-${feature.id}`} className={`workspace-inspector ${inspectorOpen ? "is-open" : ""}`}><LiveAssessmentLog assessment={feature.rfe.assessment} preparation={feature.rfe.preview} qualityGate={feature.rfe.quality_gate} strat={feature.strat} epics={feature.epics} mode={mode} /><AssessmentResults assessment={feature.rfe.assessment} strat={{ ...feature.strat, epics: feature.epics }} mode={mode} /></aside>
          </div>}
        </section>
      </div>
    </PageSection>
  );
}

export default function App() {
  const [features, setFeatures] = useState([]);
  const [targetVersions, setTargetVersions] = useState([]);
  const [selected, setSelected] = useState(null);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [createDraft, setCreateDraft] = useState(null);
  const [stratOpen, setStratOpen] = useState(false);
  const [locationPath, setLocationPath] = useState(browserLocation);
  const route = parseRoute(locationPath);
  const navigate = (path) => { window.history.pushState({}, "", path); setLocationPath(browserLocation()); };
  const loadFeatures = async () => { setLoading(true); try { setFeatures(await api("/api/features")); setError(""); } catch (err) { setError(err.message); } finally { setLoading(false); } };
  const loadTargetVersions = async () => { try { setTargetVersions(await api("/api/jira/versions?project=RHAIRFE")); } catch (_) { setTargetVersions([]); } };
  useEffect(() => { const handlePopState = () => setLocationPath(browserLocation()); window.addEventListener("popstate", handlePopState); return () => window.removeEventListener("popstate", handlePopState); }, []);
  useEffect(() => { if (route.kind === "portfolio") loadFeatures(); }, [route.kind]);
  useEffect(() => { if (route.kind === "portfolio" || route.kind === "feature") loadTargetVersions(); }, [route.kind]);
  useEffect(() => {
    let cancelled = false;
    setStratOpen(false);
    setError("");
    if (route.kind === "portfolio" || route.kind === "test-editor") { setSelected(null); setCreating(false); setCreateDraft(null); return; }
    if (route.kind === "create") {
      setSelected(null); setCreating(true); setCreateDraft(null);
      if (route.draft) api(`/api/features/${route.draft}`).then((item) => { if (!cancelled) setCreateDraft(item); }).catch((err) => { if (!cancelled) setError(err.message); });
      return () => { cancelled = true; };
    }
    setCreating(false);
    setSelected(null);
    const path = route.kind === "feature" ? `/api/features/${route.id}` : `/api/strats/${route.ticket}`;
    api(path).then((item) => { if (!cancelled) setSelected(item); }).catch((err) => { if (!cancelled) setError(err.message); });
    return () => { cancelled = true; };
  }, [route.kind, route.id, route.ticket, route.draft]);
  const openFeature = (id) => navigate(`/features/${encodeURIComponent(id)}`);
  const handleDraftSaved = (item) => { setFeatures((current) => current.some((feature) => feature.id === item.id) ? current.map((feature) => feature.id === item.id ? item : feature) : [...current, item]); setCreateDraft(item); const draftPath = `/features/new?draft=${encodeURIComponent(item.id)}`; if (browserLocation() !== draftPath) navigate(draftPath); };
  const assessDraft = async (item) => { const updated = await api(`/api/features/${item.id}/assess`, { method: "POST", body: JSON.stringify({ rfe_input: item.rfe.input }) }); setFeatures((current) => current.map((feature) => feature.id === item.id ? updated : feature)); setCreating(false); setSelected(updated); navigate(`/features/${encodeURIComponent(item.id)}`); return updated; };
  const deleteFeature = async (id) => { await api(`/api/features/${id}`, { method: "DELETE" }); setFeatures((current) => current.filter((item) => item.id !== id)); setSelected(null); navigate("/features"); };
  const refreshFeature = async (id, action, payload) => { if (["__assess_poll__", "__prepare_poll__", "__review_poll__", "__submit_poll__", "__rfe_quality_poll__", "__strat_poll__", "__epic_poll__"].includes(action)) { const updated = await api(`/api/features/${id}`); setSelected(updated); setFeatures((current) => current.map((item) => item.id === id ? updated : item)); return updated; } const path = action === "__assess__" ? `/api/features/${id}/assess` : `/api/features/${id}/actions`; const updated = await api(path, { method: "POST", body: JSON.stringify(action === "__assess__" ? payload : { action, ...payload }) }); setSelected(updated); setFeatures((current) => current.map((item) => item.id === id ? updated : item)); return updated; };
  const openStrat = (ticket) => { const normalized = ticket.trim(); if (normalized) { setStratOpen(false); navigate(`/strats/${encodeURIComponent(normalized)}`); } };
  const startCreate = () => { setSelected(null); setError(""); navigate("/features/new"); };
  const goHome = () => { setSelected(null); setCreating(false); setError(""); navigate("/features"); };
  const workspaceRoute = route.kind === "feature" || route.kind === "strat";
  const modePath = (mode, stage = null, view = null) => {
    const normalizedMode = ["rfe", "strat", "epic"].includes(mode) ? mode : "rfe";
    const params = new URLSearchParams({ mode: normalizedMode });
    if (stage != null) params.set("stage", String(stage));
    if (view) params.set("view", view);
    return `/features/${encodeURIComponent(selected.id)}?${params.toString()}`;
  };
  return <><Header onHome={goHome} onCreate={startCreate} onReview={() => setStratOpen(true)} />{error && !selected && !creating && <Alert variant="danger" title={error} isInline className="global-alert" />}<main>{route.kind === "test-editor" ? <TestEditorPage onBack={goHome} /> : workspaceRoute ? selected ? <Workspace feature={selected} initialMode={route.mode} initialStage={route.stage} initialView={route.view} onBack={goHome} onDelete={deleteFeature} onRefresh={refreshFeature} onModeChange={(mode, stage, view) => navigate(modePath(mode, stage, view))} targetVersions={targetVersions} /> : <div className="route-loading"><Spinner size="xl" aria-label="Loading feature" /></div> : route.kind === "create" ? <CreateFeatureWorkspace initialDraft={createDraft} onBack={goHome} onDraftSaved={handleDraftSaved} onAssess={assessDraft} /> : <Portfolio features={features} search={search} setSearch={setSearch} onSelect={openFeature} onCreate={startCreate} onReview={() => setStratOpen(true)} loading={loading} />}</main><StratLookupModal isOpen={stratOpen} onClose={() => setStratOpen(false)} onOpen={openStrat} /></>;
}
