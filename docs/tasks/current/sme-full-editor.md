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
- Comments (step 2) will be added to the read-only pane only and saved as
  quoted text inside the SME input, so refinement needs no new input.

## Steps

- [x] Step 1: view switch, full-page editor, real strategy and SME input,
  save/refine through the existing actions.
- [ ] Step 2: line comments on the strategy pane, written into the SME input as
  quoted review notes.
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

## Status

Current
