# Task: Verify Source Flows and Form Inputs

## Goal

Compare the rapid prototype against the checked-out `rfe-creator`, `assess-rfe`, `strat-creator`, and `assess-strat` implementations so the first design iteration does not invent the lifecycle.

## Acceptance Criteria

- [x] RFE creation inputs match the source creation questions and metadata.
- [x] RFE review includes assessment, technical feasibility, revision, and re-assessment before submit.
- [x] STRAT keeps Business Need immutable and exposes Staff Engineer / SME Input separately.
- [x] STRAT review outcomes distinguish rubric pass from needs attention.
- [x] Needs-attention strategies route to push/re-evaluation rather than signoff.
- [x] Source references and prototype changes are recorded.

## Evidence

- `docs/notes/source-flow-audit.md`
- `checkouts/rfe-creator/.claude/skills/rfe.create/SKILL.md`
- `checkouts/rfe-creator/.claude/skills/rfe.review/SKILL.md`
- `checkouts/rfe-creator/.claude/skills/rfe.create/rfe-template.md`
- `checkouts/strat-creator/.claude/skills/strategy-create/SKILL.md`
- `checkouts/strat-creator/.claude/skills/strategy-refine/strat-template.md`
- `checkouts/strat-creator/.claude/skills/strategy-review/SKILL.md`
- `checkouts/strat-creator/.claude/skills/strategy-signoff/SKILL.md`
- `prototype/index.html`
- `prototype/app.js`

## Notes

The source repositories remain read-only reference checkouts. The prototype intentionally simulates their actions and does not invoke Jira or agents.
