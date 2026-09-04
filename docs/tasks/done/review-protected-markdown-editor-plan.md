# Task: Review the Protected Markdown Editor Plan

## Goal

Make the protected Markdown editor plan implementable, internally consistent,
and compatible with the current frontend routing and lifecycle artifact ledger.

## Context

The initial plan identifies the right interaction goals but leaves key editor
semantics unresolved: Markdown line identity, annotation ownership, transaction
protection, local save behavior, and the relationship between editable working
documents and immutable lifecycle snapshots.

## Acceptance Criteria

- [x] The plan distinguishes editable structured content, normalized Markdown,
      frontmatter, and annotation state.
- [x] Lockable blocks, logical lines, and text ranges have precise semantics.
- [x] Transaction filtering, anchor mapping, undo/redo, and stale annotations
      have testable behavior.
- [x] The route, dependency, test, and local persistence approach match the
      current React/Vite application.
- [x] Future persistence is compatible with ADR-0005 and does not imply that
      immutable snapshots are edited in place.
- [x] Risks, phased tasks, and MVP acceptance criteria are concrete enough to
      guide implementation.

## Files Likely Involved

- `docs/plans/test-editor.md`
- `PLAN.md`
- `docs/notes/session-log.md`

## Status

Done

## Verification

- Reviewed `PLAN.md`, the active frontend/full-stack tasks, ADR-0003 through
  ADR-0005, the session log, the frontend route parser and package manifest,
  and the existing feature/snapshot API boundaries.
- Cross-checked the plan against the official Tiptap Markdown, UniqueID, and
  Comments documentation and the ProseMirror transaction/mapping references
  linked from the plan.
- `git diff --check` passed for tracked changes.
- `git diff --no-index --check /dev/null docs/plans/test-editor.md` reported no
  whitespace errors (exit 1 is expected because the plan is a new untracked
  file in the current worktree).
- No application build was run because this task changes documentation only.
