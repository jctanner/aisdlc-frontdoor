# Task: Optional full-page editor for SME input

## Goal

Offer the CodeMirror split editor from `/test-editor` as an optional second
view of the STRAT **SME input** step: the current strategy read-only on the
left and the Staff Engineer / SME input editable on the right. The existing
form stays the default.

## Decisions

- The SME input sub-tab gets a **Form | Full editor** switch. The editor view
  drops the lifecycle sidebar and the Claude-runs inspector so both panes get
  the page width; switching back restores the normal workspace.
- `?view=editor` keeps the editor across refreshes. Choosing any other tab or
  lifecycle step returns to the form view.
- Both views edit one draft owned by the workspace, so switching views keeps
  unsaved text. Polling refreshes no longer reset the draft; it resets only when
  the saved SME input changes.
- Saving and refining use the existing `save_sme_input` and `refine_strat`
  actions. Starting refinement from the editor switches back to the form view,
  where the run log is shown.
- The read-only pane shows `strat.strategy_markdown` without its SME section,
  using the same section bounds as the backend (heading to the next `## `).
- Review notes (comments) are made on the read-only strategy pane only and
  are stored as quoted text inside the SME input, so the SME input remains the
  only record and refinement needs no new input. Format:

  ```markdown
  **Review note — 4 Affected Customers**
  > **Platform administrators** who field and triage the quota-related support requests that result.

  Name the support queue these admins triage; it sets the success metric baseline.
  ```

- A note is anchored by its quote, located in the strategy by text with
  whitespace ignored, not by line number. Edits elsewhere cannot misplace it;
  a note whose quote no longer appears (usually because refinement rewrote
  it) is counted as "not in current strategy" instead of being highlighted in
  the wrong place. Quotes over 400 characters are shortened with ` …` and match
  by prefix.
- Notes are edited or deleted as ordinary text in the SME pane. Level-1 and
  level-2 headings in a note body are demoted to `###` because a `## ` line
  would end the SME section in the strategy file.

## Steps

- [x] Step 1: view switch, full-page editor, real strategy and SME input,
  save/refine through the existing actions.
- [x] Step 2: review notes on the strategy pane, written into the SME input as
  quoted text; quotes highlighted in the strategy; clicking a highlight shows
  its note in the SME pane.
- [ ] Step 3: remaining `/test-editor` review fixes, Playwright coverage, and
  update `docs/plans/test-editor.md` to the CodeMirror design.

## Verification (step 1)

- `deploy/scripts/05o-build-aisdlc-frontdoor.sh` (Vite production build) passed.
- Playwright on feature-3, SME input step, without saving: the switch sets
  `view=editor`; the sidebar and inspector are hidden; both panes scroll
  independently; the TOC scrolls the strategy pane; the strategy pane rejects
  typing; typing in the SME pane marks the draft unsaved; the draft survives
  Form ↔ Full editor switches; refresh keeps the editor; another tab drops
  `view`; no horizontal overflow at 1920, 1280 and 960 px; `/test-editor` still
  loads; no page errors.

## Verification (step 2)

- `node --test src/editor/reviewNotes.test.js`: 8 passed (format, heading
  demotion, append, parse with offsets, whitespace-tolerant location, missing
  quote, shortened quote, section lookup).
- Production build passed.
- Playwright on feature-3 without saving: selecting a strategy line offers
  "Add review note · lines 14–14"; the form names the section
  (`4 Affected Customers`) and focuses the note box; Ctrl+Enter appends the
  quoted note to the SME input and marks it unsaved; the quote is highlighted
  in the strategy; clicking the highlight scrolls the SME pane to the note and
  selects its header; editing the quote in the SME pane removes the highlight
  and shows "1 not in current strategy"; the note appears in the form view's
  text box; no requests were sent and no page errors.

## Status

Current
