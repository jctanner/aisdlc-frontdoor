# Plan: Protected Markdown Editor

## Status

Phases 1 and 2 are done, and the editor is integrated into the STRAT workflow
as an optional SME input view. The design changed during phase 2: see **As
built** below, which supersedes the Tiptap-specific sections that follow. Those
sections are kept as the record of the original proposal and of the phase 1
feasibility work.

## As built

- **Engine.** The editable surface is CodeMirror 6 Markdown source, not a
  Tiptap rich-text view. Markdown text is the only content authority, so there
  is no Markdown → Tiptap JSON → Markdown round trip in the product path. The
  phase 1 Tiptap modules, their tests and the `@tiptap/*` and `jsdom`
  dependencies were removed once CodeMirror was chosen; they remain in git
  history (`src/frontend/src/editor/feasibility/` before the removal commit).
  The frontmatter helpers (`editor/markdownEnvelope.js`) and the sample
  strategy (`editor/fixture.md`) moved up into `editor/`.
- **Shared editor.** `editor/MarkdownCodeEditor.jsx` is the CodeMirror
  component used by `/test-editor` and by the feature workspace;
  `editor/markdownOutline.js` builds the numbered heading TOC.
- **Protection.** Instead of user-created locks, a transaction filter accepts
  document changes only inside the `## Staff Engineer / SME Input` section
  (`/test-editor`) or rejects all changes (read-only panes). The filter checks
  every transaction, so typing, paste, cut, drop, and undo/redo are covered.
  Programmatic document replacement (reset, external sync) bypasses the filter
  and is kept out of undo history.
- **Comments are anchored by quote.** A comment keeps the quoted text it was
  made on and is located by that text (whitespace-insensitive) rather than by
  line number or block ID, using `editor/reviewNotes.js`. Edits elsewhere
  cannot move a comment onto other content; a comment whose quote no longer
  exists is kept and shown as stale.
- **Workflow integration.** The STRAT **SME input** step has a
  **Form | Full editor** switch (`editor/SmeEditor.jsx`). The full editor
  shows the current strategy read-only beside the editable SME input. Review
  notes made on the strategy are stored as quoted text inside the SME input
  itself, so they reach `strategy-refine` through the existing section with no
  new storage or API. See
  [the SME full editor task](../tasks/current/sme-full-editor.md).
- **Persistence.** `/test-editor` saves the document and its comments together
  to browser `localStorage` on Save. The workflow editor saves through the
  existing `save_sme_input` action; SME input is closed once the strategy has
  been pushed for CI review, signed off or decomposed.
- **Not built.** User-created block/line/range locks, highlight colours,
  resolve/reopen, and the production working-document API remain proposals.

### Commands

```bash
npm --prefix src/frontend run test        # unit tests (review notes, frontmatter)
npm --prefix src/frontend run build
FRONTDOOR_E2E_URL=http://127.0.0.1:8127 npm --prefix src/frontend run test:e2e
```

`test:e2e` drives a running front door with Playwright and never saves to the
backend. Optional `FRONTDOOR_E2E_SME_FEATURE` and
`FRONTDOOR_E2E_CLOSED_FEATURE` name features whose SME input is open or
closed; `FRONTDOOR_E2E_CHROME` and `FRONTDOOR_E2E_RESOLVE` select a browser
and resolve the host without DNS. See `src/frontend/e2e/editor.e2e.test.js`.

## Goal

Add an isolated `/test-editor` route to the existing React/Vite application to
validate structured Markdown editing with protected content, highlights, and
range comments before integrating the interaction into an RFE or STRAT
workflow.

The spike must answer two questions:

1. Can the representative RFE/STRAT Markdown subset survive a semantic
   Markdown → Tiptap JSON → Markdown round trip without silent content loss?
2. Can every document-changing source-editor transaction be rejected when it
   would modify protected content, including line edits and undo/redo?

## Scope boundaries

The first implementation is a local UX and feasibility prototype.

- It does not add backend endpoints, authentication, authorization, real-time
  collaboration, threaded replies, or Jira writes.
- Client-side locks are guardrails, not a security boundary.
- The editable surface is normalized Markdown source with syntax highlighting.
  Styled HTML rendering is intentionally skipped; a separate rich-text view
  would be a future synchronization problem.
- Byte-for-byte Markdown preservation is out of scope. The supported content
  must round-trip semantically, while formatting may normalize.
- YAML frontmatter is retained as an opaque envelope and is not editable in the
  rich-text surface.
- Raw HTML, images, footnotes, and arbitrary extension syntax are out of the
  MVP. Unsupported input must produce a visible diagnostic or block saving; it
  must never disappear silently.
- Existing immutable lifecycle snapshots remain read-only. A later integration
  may edit a mutable working document and capture a new snapshot at a workflow
  boundary, but must not modify files governed by
  [ADR-0005](../decisions/ADR-0005-file-backed-lifecycle-artifacts.md) in place.

## Decisions for the prototype

### Application integration

- Extend the hand-written `parseRoute` logic in `src/frontend/src/App.jsx` with
  a `test-editor` route kind. Do not add React Router only for this spike.
- Render the editor as an isolated page within the existing PatternFly shell.
  It must not trigger feature or Jira API loading.
- Put editor components, extensions, fixtures, and tests under a dedicated
  `src/frontend/src/editor/` module rather than growing `App.jsx` further.
- Start from a checked-in Markdown fixture representative of the local RFE
  workflow. The current fixture is sourced from the requested
  `workspace/local/feature-1/local/strat-tasks/RHAISTRAT-2.md` example;
  browser code still loads only the checked-in fixture and never reads the
  ignored workspace directory at runtime.

### Editor engine and dependencies

- Use CodeMirror 6 with the Markdown language package for the editable source
  surface, line numbers, syntax highlighting, selection, and history.
- Retain Tiptap 3 on ProseMirror as the Markdown feasibility and structured
  annotation research harness; it is not the rendered editor surface.
- Pin all `@tiptap/*` packages to compatible versions in `package-lock.json`;
  do not mix majors or independently floating versions.
- Treat `@tiptap/markdown` as a feasibility risk because its current official
  documentation labels it beta. Complete the round-trip corpus before relying
  on it for saved artifacts.
- Implement comments with a local custom annotation plugin and side panel. Do
  not depend on the commercial `@tiptap-pro/extension-comments` service for the
  prototype.
- Add a small unit-test runner for editor state and transaction tests. Use
  Playwright for browser behavior, not as the only test layer.

### Content authority

The prototype has one editable content authority: normalized Markdown source.
Tiptap JSON remains a feasibility representation used to test semantic
round-tripping and structured annotation behavior. Frontmatter and annotations
are stored beside the Markdown document, not encoded into exported content.

Stable block IDs belong in annotation sidecars and are derived from logical
Markdown regions. They are intentionally absent from exported Markdown;
reloading or importing source requires explicit anchor validation or
re-anchoring.

The local Save action writes a versioned envelope to a namespaced browser
`localStorage` key. Reload restores it, and Reset fixture removes it. This save
mechanism is explicitly disposable and must be labeled as browser-local.

### Lockable units

- A **block** is an independently selectable schema node with a `blockId`, such
  as a heading, paragraph, list item, blockquote, code block, or table row.
  Container and child behavior must be covered by tests; locking a container
  protects all descendants.
- A **logical line** is a segment inside a text block separated by a
  `hardBreak` node, created by Shift+Enter or explicit Markdown hard-break
  syntax. Literal newlines inside a code block also delimit logical lines. A
  blank Markdown line creates a new block.
- A CommonMark soft line ending and a browser-wrapped visual line are not
  separately lockable because neither has stable structural identity after
  parsing.
- A **range** is a non-empty text selection that may cross blocks. Collapsed
  selections cannot create range locks, highlights, or comments.

For the conservative MVP, an insertion exactly at either endpoint of a locked
range is rejected. This avoids ambiguous affinity until boundary behavior has
been tested with real users.

### Annotation ownership and rendering

Locks, highlights, and comments are records in one sidecar annotation store.
They are not persisted as ProseMirror marks or as node-level `locked`
attributes. A custom plugin resolves their anchors and renders node or inline
decorations.

This separation allows overlapping comments/highlights and keeps review
metadata out of exported Markdown. Decorations are a view derived from the
annotation records; they are never the persisted state.

Each range anchor uses stable block IDs plus offsets measured in ProseMirror's
text coordinate system. It also retains selected text and short prefix/suffix
context for validation and best-effort recovery after import.

```json
{
  "schemaVersion": 1,
  "document": {
    "id": "test-editor-rfe-1",
    "title": "Representative RFE",
    "frontmatter": "---\nrfe_id: RHAIRFE-000\n---\n",
    "content": {
      "type": "doc",
      "content": [
        {
          "type": "heading",
          "attrs": { "level": 2, "blockId": "block-1" },
          "content": [{ "type": "text", "text": "Business Need" }]
        }
      ]
    }
  },
  "annotations": [
    {
      "id": "lock-1",
      "kind": "lock",
      "scope": "range",
      "anchor": {
        "start": { "blockId": "block-1", "offset": 0 },
        "end": { "blockId": "block-1", "offset": 13 },
        "quote": "Business Need",
        "prefix": "",
        "suffix": ""
      },
      "author": { "id": "mock-user", "name": "James Tanner" },
      "createdAt": "2026-09-03T12:00:00Z",
      "anchorState": "attached"
    }
  ],
  "revision": 1,
  "savedAt": "2026-09-03T12:00:00Z"
}
```

Block annotations may use a block target instead of a range. Highlights add a
color from an accessible fixed palette. Comments add body text and an
`open`/`resolved` status. `anchorState` is independent of comment status and is
`attached` or `stale`.

### Transaction and history semantics

- Inspect every transaction with `docChanged`; do not infer safety from the UI
  event or current selection.
- Reject the entire transaction if any step changes locked text, inserts at a
  locked range boundary, removes a locked node, changes a protected node's
  structure, or makes a lock target unresolvable.
- Apply the same rule to typing, IME composition, autocorrect, paste, drop,
  cut, selection replacement, joins/splits, list transforms, table operations,
  programmatic commands, and undo/redo.
- Copying protected content is allowed. Pasted content does not inherit locks,
  comments, highlights, or source block IDs.
- Lock/unlock and other annotation actions do not change the document and are
  not part of ProseMirror history. Undo/redo affects document edits only. An
  undo or redo that would now alter locked content is rejected with the same
  notice as a direct edit.
- After each accepted transaction, map every attached annotation anchor through
  the transaction mapping and project it back to block IDs plus offsets. A lock
  must remain attached; reject a transaction that would make it stale. If a
  non-lock target is deleted or becomes ambiguous, retain the annotation and
  mark its anchor stale. An empty highlight may be removed, but a comment is
  never silently discarded.
- Overlapping locks are independent. Removing one lock does not remove another
  lock covering the same content.

Rejected edits leave the document, selection, history, dirty state, and
annotations unchanged and announce a concise reason through an accessible
PatternFly alert or live region.

## Supported Markdown corpus

The fixture and round-trip tests must cover the Markdown used by representative
RFE and STRAT artifacts:

- YAML frontmatter passthrough;
- headings and paragraphs;
- bold, italic, strikethrough, inline code, and links;
- ordered, unordered, nested, and task lists;
- blockquotes, horizontal rules, fenced code blocks, and hard breaks; and
- GitHub-flavored tables.

The round-trip assertion is semantic: parse the exported Markdown again and
compare normalized document JSON after removing generated block IDs. Separate
golden tests verify frontmatter is reattached unchanged and supported content
is not dropped.

## Capabilities

### Editing surface

- Show document title, browser-local status, dirty/saved state, and formatting
  controls.
- Provide clear focus, selection, and disabled states using PatternFly styles.
- Expose normalized Markdown source, syntax highlighting, and import diagnostics.
- Sanitize or reject unsafe links and unsupported raw HTML.

### Locking

- Lock or unlock the current block, logical line, or selected range.
- Show a lock icon and non-color-only styling on every protected target.
- Identify which lock blocked an edit and who created it.
- Keep unlock explicit; clicking into a locked range never unlocks it.

### Highlights

- Highlight a selected range, logical line, or block.
- Add, change, and remove colors from an accessible fixed palette.
- Allow highlights to overlap comments and locks.

### Comments

- Create one comment record from a non-empty selection.
- Display its marker in the editor and its body in an associated side panel.
- Selecting either representation focuses the other.
- Resolve and reopen a comment, and retain stale comments in a dedicated panel
  state with enough quoted context to understand what was lost.
- Keep comments single-level; replies, mentions, and notifications are out of
  scope.

## Implementation phases

1. **Feasibility corpus** — Pin compatible Tiptap packages; parse, serialize,
   and reparse the representative fixture; document normalization and failures;
   prove that a ProseMirror plugin can reject text and structural transactions.
2. **Route and shell** — Add the custom `/test-editor` route, isolated editor
   module, PatternFly layout, synthetic fixture, CodeMirror source editor, and
   direct-navigation smoke test.
3. **Identity and anchors** — Add stable IDs to every lockable node, the
   versioned annotation schema, anchor resolution/mapping, duplicate-ID repair,
   and stale-anchor tests.
4. **Locking** — Add block, logical-line, and range commands, decorations,
   transaction filtering, rejection notices, and the complete edit-operation
   unit matrix.
5. **Highlights and comments** — Add overlapping annotation decorations,
   palette controls, the comment side panel, resolve/reopen behavior, and stale
   states.
6. **Browser-local save** — Save/reload/reset the versioned envelope, expose
   dirty/saving/saved/error states, export normalized Markdown, and preserve
   frontmatter.
7. **Accessibility and browser verification** — Verify keyboard-only use,
   focus movement, screen-reader names and announcements, narrow layout, and
   Playwright flows.
8. **Lifecycle integration (later)** — After the
   [state-authority decision](../tasks/pending/define-state-authority-model.md),
   define a mutable RFE/STRAT working-document API, authenticated lock
   enforcement, revision conflicts, and creation of immutable ADR-0005
   snapshots at lifecycle boundaries.

## Verification strategy

### Unit tests

Exercise the extension/plugin directly for:

- typing, deletion in both directions, cut, paste, drop, and range replacement;
- input at both lock boundaries;
- joins, splits, wrapping, lifting, list changes, table row/cell changes, and
  parent deletion;
- programmatic replacement, full-document replacement, undo, and redo;
- nested and overlapping locks;
- anchor mapping, total deletion, ambiguous reattachment, and stale comments;
  and
- parse → serialize → parse equivalence for every corpus fixture.

### Playwright

Verify direct navigation and refresh at `/test-editor`, edit an unlocked range,
reject representative locked edits, lock/unlock each scope, overlap a highlight
and comment, resolve/reopen a comment, save/reload/reset local state, inspect the
Markdown preview, and complete the core flow with the keyboard.

### Required commands

Add stable frontend scripts for the new tests, then record the exact commands in
each task. At minimum, every phase must pass:

```bash
npm --prefix src/frontend run test
npm --prefix src/frontend run build
npm --prefix src/frontend run test:e2e
```

## Future persistence constraints

Do not add `/api/test-editor/*` as a production resource. The eventual API must
attach a mutable working document to the existing feature and lifecycle model,
use optimistic concurrency, and distinguish document edits from authorized
annotation changes. A provisional shape is:

```text
GET    /api/features/:featureId/working-documents/:lifecycle
PUT    /api/features/:featureId/working-documents/:lifecycle
POST   /api/features/:featureId/working-documents/:lifecycle/annotations
PATCH  /api/features/:featureId/working-documents/:lifecycle/annotations/:id
DELETE /api/features/:featureId/working-documents/:lifecycle/annotations/:id
```

The state-authority ADR must decide whether the server stores Tiptap JSON,
Markdown plus sidecars, or both; who can unlock content; and how Jira changes
are reconciled. Content writes must include a base revision, fail on conflict,
and be validated against the server's current locks. A client cannot bypass a
lock by omitting or deleting it in the same request.

## Risks and decision gates

- **Markdown beta/normalization:** Do not proceed beyond phase 1 if supported
  constructs disappear or change meaning. Record the failing corpus and choose
  custom handlers/serializer or narrow the supported subset explicitly.
- **Lock correctness:** A selection-only or DOM-event-only guard is
  insufficient. The transaction matrix is a release gate for the local MVP.
- **Stable identity:** Block IDs do not survive Markdown-only export. Production
  persistence must retain structured content or provide an explicit,
  test-backed re-anchoring policy.
- **Nested structures:** Lists, blockquotes, code blocks, and tables expose
  different position and parent-deletion behavior. Do not claim complete block
  locking until each is covered.
- **Licensing and services:** The custom local comment path avoids committing
  the prototype to Tiptap's paid Comments service. Revisit build-versus-buy
  before production collaboration work.
- **Security:** Client locks, `localStorage`, mock identity, and link filtering
  do not provide production authorization or durable integrity.

## MVP acceptance criteria

- `/test-editor` works by direct navigation, refresh, browser history, and the
  current custom route parser without loading feature data.
- A checked-in synthetic RFE/STRAT fixture loads, and every supported construct
  passes semantic Markdown round-trip tests without silent loss.
- Frontmatter is exported unchanged and remains outside the source annotations.
- Unlocked content is editable; locked blocks, logical lines, and ranges reject
  all covered text and structural changes.
- Lock protection still applies to undo/redo, paste, drop, cut, programmatic
  commands, and parent deletion.
- Highlights support add/change/remove and can overlap locks and comments.
- Comments support add/view/resolve/reopen and retain a visible stale state when
  their anchor is lost.
- Annotation changes survive document undo/redo and explicit browser-local
  save/reload; an undo that conflicts with a current lock is rejected.
- Exported Markdown excludes block IDs, locks, highlights, and comments.
- Controls and rejection notices are keyboard accessible and do not rely on
  color alone.
- Unit tests, Playwright tests, and the frontend production build pass with
  commands recorded in the implementing tasks.

## Recommended first task

Implement only phase 1 as a time-boxed feasibility task. Its deliverable is a
checked-in Markdown corpus, normalized round-trip expectations, and focused
ProseMirror transaction tests. Do not build the full editor shell until those
two technical gates pass.

## References reviewed

- [Tiptap Markdown basic usage](https://tiptap.dev/docs/editor/markdown/getting-started/basic-usage)
- [Tiptap Markdown editor API](https://tiptap.dev/docs/editor/markdown/api/editor)
- [Tiptap UniqueID extension](https://tiptap.dev/docs/editor/extensions/functionality/uniqueid)
- [Tiptap Comments overview](https://tiptap.dev/docs/comments/getting-started/overview)
- [CodeMirror reference manual](https://codemirror.net/docs/ref/)
- [ProseMirror guide: transactions, mappings, and decorations](https://prosemirror.net/docs/guide/)
- [ProseMirror reference: `filterTransaction`](https://prosemirror.net/docs/ref/#state.PluginSpec.filterTransaction)
