# Session Log

## 2026-09-03 — Keep the editor scrollbar at the surface edge

- Diagnosed the `/test-editor` scrollbar appearing in the middle of the page:
  CodeMirror was rendering at 630px inside a 1246px editor surface.
- Constrained `.cm-editor` to fill the available width and disabled the
  PatternFly card's competing overflow, leaving the CodeMirror surface as the
  desktop scroll container.
- Verified with `/tmp/test-editor.sh`: 11 tests passed, production build
  passed, direct `/test-editor` smoke passed with no page errors, and the
  CodeMirror width now matches the editor surface.
- Replaced the fixture with the requested local `RHAISTRAT-2.md` STRAT example;
  its YAML frontmatter is retained by the existing opaque envelope handling.
- Changed `/test-editor` to document-level scrolling with a generated heading
  TOC on the left, a central natural-height source editor, and a comments rail
  on the right. Verified TOC navigation scrolls the PatternFly page section;
  CodeMirror has no internal scrollbar.
- Investigated apparent document/TOC duplication and found three concatenated
  copies in the local RHAISTRAT-2 source artifact. The fixture now keeps the
  first complete copy and excludes the two shorter repeats.
- Changed TOC labels to hierarchical Markdown outline numbering so child
  headings increment within their parent section instead of sharing one global
  sequence.
- Widened the complete desktop layout, including TOC and comments, to
  `calc(100% - 32px)` so the page has a compact 16px side gutter.
- Increased the desktop TOC column by 15%, from `220px` to `253px`, and scaled
  the intermediate responsive column accordingly.
- Added bright level-aware syntax highlighting for Markdown headings in the
  dark CodeMirror source editor.
- Added bright, heavier styling for strong Markdown emphasis and a distinct
  italic emphasis color.
- Restricted source edits to the Staff Engineer / SME Input section with a
  CodeMirror transaction filter; external reset synchronization is explicitly
  annotated so Reset fixture still works.
- Made comment cards navigable: clicking a card selects its line range and
  scrolls the document viewport to the referenced source lines.
- Added a layout selector for the current single-editor view or a split view
  with a 15% TOC, immutable Markdown pane, and dedicated SME input pane.
  Verified the split panes render at 578px each at a 1440px viewport; the
  immutable pane rejects input and the SME pane accepts it.
- Converted comments into a collapsible drawer, expanded by default in the
  single-document view and collapsed by default in split mode. In split mode
  the drawer floats at the upper-right so the toolbar toggle has an immediate
  visible effect without changing editor column proportions.
- Refined the split-mode drawer into a full-height right-edge panel below the
  navbar with slide-in/slide-out animation and independent comment scrolling.
- Added an in-drawer close control because the full-height panel can cover the
  page-level comments toggle while open.
- Replaced the protected-editor title area and duplicate card toolbar with a
  sticky text-editor control bar containing document identity, Save, Reset,
  layout selection, comments toggle, and status.
- Flattened the desktop layout selector to a single aligned toolbar row.
- Removed the redundant visible “Layout” label while retaining the select's
  accessible `aria-label`.
- Split mode now gives the TOC, immutable Markdown, and SME input independent
  scroll regions so navigation remains available while panes move.
- Reduced editor card and surface padding/radius to a 1px boundary so the
  text areas use more of the available screen.
- Tightened the editor pane title bars to 4px vertical padding, explicitly
  overriding PatternFly's title padding custom properties.
- Added consistent spacing between editor titles and their status badges.
- Aligned the global navbar inner container with the editor's 16px page
  gutters.
- Aligned the split-view TOC with the editor title bars and kept it in the
  shared reference scroll flow.
- Routed split-view TOC and comment jumps to the relevant local scroll
  container for the immutable or SME editor.

## 2026-09-03 — Add `/test-editor` route and shell

- Fixed the custom route parser so `/test-editor` no longer falls through to
  the feature portfolio.
- Added an isolated PatternFly shell with the synthetic Markdown fixture,
  browser-local save/reset, dirty state, and normalized Markdown source.
- Replaced the rich-text projection with a CodeMirror Markdown source editor
  featuring syntax highlighting, line numbers, wrapping, history, and keyboard
  editing. Markdown is now the editable authority for the shell.
- Made the editor page a viewport-height flex layout so the CodeMirror surface
  consumes the available height below the page header and toolbar.
- Expanded the fixture to exercise scrolling, then constrained the desktop
  CodeMirror surface to the viewport-derived card height so long content scrolls
  internally instead of expanding the page.
- Verified direct Playwright navigation at `/test-editor` with no page errors,
  11 feasibility tests, and a passing production build.
- Kept the shell task current for responsive/keyboard verification and the
  locking, highlighting, and comments interactions.

## 2026-09-03 — Protected Markdown editor feasibility

- Added the current Phase 1 feasibility task and pinned Tiptap 3 plus jsdom
  dependencies in the frontend.
- Added a representative Markdown corpus with frontmatter, lists, task lists,
  tables, code, and hard breaks.
- Added frontmatter envelope helpers and a conservative ProseMirror protected
  range transaction extension.
- Verified semantic Markdown round-trip and protected text/structural edits
  with `npm test`; verified the frontend build with `npm run build`.
- Completed the feasibility gates with stable block identity, logical-line
  ranges, annotation mapping, unsupported-syntax diagnostics, and 11 passing
  tests. The isolated `/test-editor` shell is now ready to begin.

## 2026-09-03 — Review protected Markdown editor plan

- Revised the editor proposal into a gated, phased implementation plan aligned
  with the current custom frontend router and PatternFly shell.
- Defined Tiptap JSON as the prototype's editable content authority, normalized
  Markdown as derived output, frontmatter as an opaque envelope, and locks,
  highlights, and comments as sidecar annotations rendered by decorations.
- Defined structural block, hard-break line, range-lock, transaction-filtering,
  undo/redo, anchor-mapping, and stale-comment behavior.
- Added a browser-local save boundary, semantic Markdown round-trip corpus,
  unit and Playwright verification matrices, and explicit Tiptap beta/licensing
  risks.
- Kept lifecycle snapshots immutable and deferred the working-document API and
  server-enforced locks to the state-authority decision.

## 2026-09-03 — Fix STRAT lookup modal display

- Corrected the PatternFly 6 modal to use `ModalHeader`, `ModalBody`, and
  `ModalFooter`; legacy `title` and `actions` props had been rendered as inert
  DOM attributes.
- Constrained the lookup modal to a centered responsive 640px width and added
  explanatory text.
- Verified with Playwright at 1440x1000 and `npm run build`; screenshot saved at
  `/tmp/strat-review-modal-fixed.png`.

## 2026-08-24 — Lifecycle agent run history

- Replaced the singleton Claude console selection with lifecycle-scoped run
  navigation for RFE, STRAT, and EPIC tabs.
- Added synchronized center step tabs for each lifecycle group so completed
  workspaces, especially STRAT SME input, remain directly revisitable.
- Moved the SME input card ahead of the generated strategy when that step is
  selected, keeping the editable human-owned content above the fold.
- Added bounded, immutable STRAT snapshots and five artifact-history tabs:
  initial, initial refined/reviewed, SME input, post-SME refined/reviewed, and
  sign-off.
- Conservatively recovered existing snapshots without substituting a later
  document for the unavailable initial reviewed strategy.
- Generalized snapshotting into a file-backed artifact ledger covering RFE,
  STRAT, and EPIC stages, with content hashes, immutable versions, provenance,
  and lazy list/detail APIs.
- Migrated embedded STRAT snapshots out of feature metadata and validated
  content deduplication plus changed-content versioning.
- Preserved parsed/raw views and live auto-follow behavior for the selected run.
- Added a Historical state and Return to latest action.
- Verified six traversable STRAT runs for `RHAIRFE-2` with Playwright.
- Recorded append-only retry persistence as a separate pending backend task.

## 2026-08-06 — Initial prototype setup

- Read the agent work ledger and AI SDLC Front Door proposal.
- Confirmed this project folder has no existing application scaffold.
- Chose a dependency-free static prototype for the first milestone.
- Added the project index, milestone, current task, pending tasks, and ADR.
- Added a mock STRAT-review and RFE-creation workspace under `prototype/`.
- Made Create RFE the first and default journey, with Review STRAT as the connected second path.
- Audited the source checkouts and corrected the prototype to use explicit RFE inputs, the RFE review/submit gates, and a separate Staff Engineer / SME Input form for STRAT refinement.
- Added guided-input emphasis: highlighted borders and a moving “Start here” cue identify the current typing target and single next-action button.
- Clarified the lifecycle: PMs create and review/refine RFEs; STRAT review begins by searching or selecting an existing `RHAISTRAT-*` ticket, while the RFE handoff is an initial clone rather than direct STRAT creation.
- Reworked the prototype entry point into a feature portfolio table with linked RFE/STRAT keys; `Create feature` starts RFE work, and clicking a feature opens the unified workspace in the appropriate intent.
- Replaced the post-submit direct STRAT clone with the pipeline gate: set Target Version and verify `rfe-creator-autofix-rubric-pass` before enabling the clone action.

## Next Session

- Review the prototype with stakeholders.
- Record design feedback as task files rather than leaving it only in chat.
- Turn the highest-value feedback into the next current task.
