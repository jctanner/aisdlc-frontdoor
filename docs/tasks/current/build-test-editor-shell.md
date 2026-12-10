# Task: Build the isolated protected Markdown editor shell

## Goal

Add the isolated `/test-editor` route and a local-only editor page using the
Phase 1 feasibility modules and checked-in synthetic fixture.

## Acceptance criteria

- [x] `/test-editor` works by direct navigation and refresh.
- [x] The page does not load feature or Jira data.
- [x] The representative Markdown fixture renders in an editable surface.
- [x] Markdown source is the editable authority and uses syntax highlighting.
- [x] Browser-local saved/dirty status is visible.
- [x] PatternFly layout is responsive and keyboard accessible.

## Findings

- The application uses the custom `parseRoute` function rather than React
  Router. `/test-editor` now has an explicit route kind and bypasses feature and
  Jira loading.
- The initial Tiptap shell must not manually call `editor.destroy()` when using
  `useEditor`; React Strict Mode can reuse the managed instance and produce a
  null command manager.
- The editor surface is now CodeMirror Markdown source rather than a Tiptap
  rich-text projection; this preserves the user's preferred Markdown view and
  makes line-oriented locking/highlighting natural.
- The editor page and card use a flex-column viewport layout so CodeMirror
  expands into the available height instead of using a fixed 680px surface.
- Long documents now scroll inside the CodeMirror surface on desktop; the
  page/card height remains viewport-derived. Mobile switches back to natural
  page flow with a minimum editor height.
- CodeMirror initially sized itself to its content width, placing its vertical
  scrollbar near the middle of the card. The editor now has an explicit full
  width/min-width constraint, and the PatternFly card's competing overflow is
  disabled so the editor is the sole desktop scroll container.
- The checked-in editor fixture now uses the requested `RHAISTRAT-2.md` local
  STRAT example's first complete copy, including frontmatter, business need,
  generated strategy, technical approach, requirements, risks, and process
  gates. The source artifact contains two later concatenated repeats, which
  are excluded from the fixture to avoid duplicating the document and TOC.
- The desktop page now owns vertical scrolling for the complete document;
  CodeMirror no longer has an internal scrollbar. A generated heading TOC is
  pinned on the left, and a comments rail is pinned on the right with an empty
  state ready for annotation work.
- TOC labels use hierarchical outline numbering (`1`, `1.1`, `1.2`, `2`)
  instead of one global heading sequence.
- The full TOC/editor/comments layout uses the available desktop width with a
  16px gutter on each side instead of the earlier 90% page constraint.
- The desktop TOC column is 15% wider (`253px`) to give longer nested heading
  labels more room without reducing the flexible editor column.
- Markdown headings use a bright CodeMirror highlight palette with level-based
  color and weight differences for contrast against the dark source surface.
- Strong Markdown emphasis (`**text**`) is now bright white and heavier, with
  italic emphasis also receiving a distinct readable color.
- Document-changing CodeMirror transactions are now accepted only inside the
  `## Staff Engineer / SME Input` section; the rest of the source is read-only,
  including paste, delete, undo, and redo attempts.
- Clicking a comment card selects its referenced line range and scrolls the
  document viewport to bring those lines into focus.
- Added a single layout selector with a split mode: approximately 15% TOC,
  equal flexible immutable and SME editor columns, and a floating comments
  drawer. The immutable pane remains read-only while SME edits are composed
  back into the full Markdown source.
- Comments are now a collapsible drawer: expanded by default in single-document
  mode and collapsed by default in split mode, with a toolbar toggle and count.
  In split mode the drawer is a full-height right-edge panel that slides in
  below the navbar instead of appearing as a floating popup. It includes an
  in-drawer close control so the drawer cannot obscure its own toggle.
- Replaced the page title/subtitle and inner action toolbar with a sticky,
  text-editor-style control bar containing document identity, Save, Reset,
  layout selection, comments toggle, and save status.
- The layout selector is a compact unlabeled select inline with the other
  desktop control-bar actions; its accessible `aria-label` identifies it to
  assistive technology, and only its mobile presentation stacks vertically.
- Split mode now uses independent scrolling: the TOC, immutable Markdown, and
  SME input each have their own scroll region so navigation remains available
  while either document pane moves.
- Reduced editor card-body padding to a 1px gutter and flattened the editor
  card/surface corners to reclaim screen space around the text areas while
  retaining a minimal boundary between content and chrome.
- Reduced the editor pane title-bar padding to 4px vertically so the pane
  labels consume less screen height, including PatternFly's custom-property
  padding rules.
- Added an 8px title-to-badge gap on PatternFly's inner editor card title row,
  while keeping the single-document status badges right-aligned.
- Aligned the global navbar content to the editor's 16px page gutters so the
  brand is left-aligned and the actions/user identity are right-aligned with
  the full-width editor layout.
- Aligned the split-view TOC with the editor title bars by removing the
  inherited 18px sticky offset; the TOC now scrolls naturally with the
  immutable source in their shared reference region.
- Updated split-view TOC and comment navigation to scroll the correct local
  editor container instead of the hidden page-level scroller.

- Review fixes (2026-12-09): comments are anchored by their quoted text, so
  lines added above a comment no longer leave its card and highlight on other
  content, and a comment whose text is gone is shown as stale; comments are
  saved with the document by Save instead of on every change; clicking inside
  a comment card (text box, Edit, Delete) no longer moves focus to the editor;
  a new comment cancelled before it has text is discarded; comment cards are
  keyboard-focusable and open with Enter or Space; split-view SME line numbers
  use whole-document numbering to match comment cards; the read-only split
  pane accepts selections for comments; the split-view comments drawer starts
  below the control bar; the first load reports "Fixture (not saved)"; reset
  is no longer an undo step.

## Verification

- `/tmp/test-editor.sh`
- Playwright direct navigation: `/test-editor` rendered the expected page
  heading, editable `.cm-editor`, line-number gutter, no preview pane, and no
  page errors; at a 1000px viewport the card measured 700px and the editor
  surface measured 527px with the long fixture.
- Playwright layout smoke: the page scroll container advanced from `0` to
  `9463px` after selecting the last TOC heading; the TOC rendered 47 items and
  CodeMirror reported `overflow-y: visible`.
- Playwright split-scroll smoke: the TOC and immutable source share a
  scrollable reference region, while the SME CodeMirror scroller has its own
  independent scroll position.
- `npm test`: 11 passed.
- 2026-12-09: `npm test` 19 passed; `npm run test:e2e` 9 passed against the
  deployed front door (six `/test-editor` cases, three SME editor cases).
- `npm run build`: passed.
- `git diff --check`: passed.

## Status

Current
