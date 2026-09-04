# Task: Establish protected Markdown editor feasibility

## Goal

Complete Phase 1 of the protected Markdown editor plan before building the
editor shell: prove the supported Markdown corpus can round-trip semantically
through Tiptap and prove document-changing ProseMirror transactions can be
rejected when they touch protected content.

## Scope

- Pin compatible Tiptap 3 packages in the frontend.
- Add a checked-in synthetic RFE/STRAT Markdown corpus.
- Parse, serialize, and reparse supported Markdown.
- Preserve YAML frontmatter as an opaque envelope.
- Add focused transaction-filter tests for text and structural edits.
- Do not add the `/test-editor` route or backend persistence in this task.

## Acceptance criteria

- [x] Supported fixture constructs round-trip semantically without silent loss.
- [x] Frontmatter is retained unchanged outside the rich-text document.
- [x] Unsupported constructs produce diagnostics rather than disappearing.
- [x] Protected text and structural transaction cases are rejected.
- [x] Tests cover direct edits, boundaries, replacement, structural changes,
      logical lines, and anchor safety.
- [x] Frontend unit test and production build commands pass.
- [x] Findings and normalization rules are recorded in this task.

## Findings

- Tiptap Markdown parsing requires `contentType: "markdown"`; without it, a
  Markdown string is treated as HTML-like content and headings are lost.
- The checked-in fixture round-trips semantically through headings, paragraphs,
  emphasis, inline code, links, lists, task lists, blockquotes, rules, fenced
  code, tables, and hard breaks when frontmatter is split before parsing.
- Tiptap normalizes whitespace and blank-line layout. The feasibility assertion
  therefore compares normalized document JSON after removing generated IDs,
  rather than requiring byte-for-byte Markdown equality.
- ProseMirror transaction filtering must be installed through a Tiptap
  extension's `addProseMirrorPlugins`; passing a raw `Plugin` in the extensions
  array does not install it.
- The current protected-range proof uses conservative absolute document ranges.
  Stable block IDs, mapped anchors, logical-line scopes, annotation state, and
  complete structural/undo matrix remain Phase 1 follow-up work before the
  editor shell is built.

## Implemented artifacts

- `src/editor/feasibility/fixture.md`
- `src/editor/feasibility/markdownEnvelope.js`
- `src/editor/feasibility/editorSetup.js`
- `src/editor/feasibility/protectedRanges.js`
- `src/editor/feasibility/markdownEnvelope.test.js`
- `src/editor/feasibility/protectedRanges.test.js`

## Verification commands

```bash
npm --prefix src/frontend run test
npm --prefix src/frontend run build
```

Results on 2026-09-03: both commands passed.

## Findings

- Tiptap Markdown parsing requires `contentType: "markdown"`; otherwise a
  Markdown string is treated as HTML-like content and headings are lost.
- The fixture round-trips semantically through the supported RFE/STRAT subset;
  Tiptap normalizes whitespace and blank-line layout, so comparison removes
  generated IDs and empty attributes rather than requiring byte equality.
- Frontmatter remains an opaque envelope outside the editor document.
- Unsupported raw HTML, images, and footnotes now produce diagnostics.
- ProseMirror transaction filtering must be installed through a Tiptap
  extension's `addProseMirrorPlugins`; a raw Plugin in the extensions list is
  ignored.
- The protected-range proof is intentionally conservative: insertion at either
  lock boundary is rejected. Full undo/redo, paste/drop, nested-lock, and
  annotation re-anchoring matrices remain part of the locking implementation
  task, not a prerequisite for beginning the isolated shell.

## Implemented artifacts

- `src/editor/feasibility/fixture.md`
- `src/editor/feasibility/markdownEnvelope.js`
- `src/editor/feasibility/editorSetup.js`
- `src/editor/feasibility/protectedRanges.js`
- `src/editor/feasibility/blockIdentity.js`
- `src/editor/feasibility/annotationAnchors.js`
- `src/editor/feasibility/markdownDiagnostics.js`
- `src/editor/feasibility/*.test.js`

## Verification

- `/tmp/test-editor.sh`
- `npm test`: 11 passed
- `npm run build`: passed
- `git diff --check`: passed

## Status

Done — ready for the isolated `/test-editor` shell phase.
