# AI SDLC Front Door — Project Plan

## Current Milestone

- [M1 — Clickable front-door prototype](docs/milestones/M1-front-door-prototype.md)

## Plans

- [Protected Markdown editor](docs/plans/test-editor.md)

## Product Direction

Prototype a single workspace where a human reviews an existing STRAT or starts an RFE through intent and conversation. The first iteration optimizes for design feedback, not production integration.

## Active Tasks

- [Build the first front-door shell](docs/tasks/current/build-front-door-shell.md)
- [Build the minimal full-stack slice](docs/tasks/current/build-minimal-full-stack-slice.md)
- [Build the isolated protected Markdown editor shell](docs/tasks/current/build-test-editor-shell.md)

## Completed Tasks

- [Establish protected Markdown editor feasibility](docs/tasks/done/build-test-editor-feasibility.md)
- [Review the protected Markdown editor plan](docs/tasks/done/review-protected-markdown-editor-plan.md)
- [Generalize lifecycle artifact snapshots](docs/tasks/done/generalize-artifact-snapshots.md)
- [Snapshot the STRAT lifecycle](docs/tasks/done/snapshot-strategy-lifecycle.md)
- [Add lifecycle step tabs](docs/tasks/done/add-lifecycle-step-tabs.md)
- [Add agent run history to the feature workspace](docs/tasks/done/add-agent-run-history.md)
- [Verify source flows and form inputs](docs/tasks/done/verify-source-flows-and-inputs.md)

## Pending Tasks

- [Persist agent run attempts](docs/tasks/pending/persist-agent-run-attempts.md)
- [Define the state and authority model](docs/tasks/pending/define-state-authority-model.md)
- [Create representative RFE and STRAT fixtures](docs/tasks/pending/create-domain-fixtures.md)
- [Choose the first backend boundary](docs/tasks/pending/choose-backend-boundary.md)

## Open Bugs

- None recorded.

## Fixed Bugs

- [STRAT lookup modal collapse](docs/bugs/fixed/strat-lookup-modal-collapse.md)
- [SME pull missing from console history](docs/bugs/fixed/sme-pull-missing-from-console.md)
- [EPIC tab resets to RFE](docs/bugs/fixed/epic-tab-route-reset.md)
- [Feature reads fail after STRAT clone](docs/bugs/fixed/epic-state-none-after-strat-clone.md)
- [Snapshot history lost; initial strategy unavailable](docs/bugs/fixed/snapshot-manifest-history-lost.md)
- [Quality gate summary unformatted](docs/bugs/fixed/quality-gate-summary-unformatted.md)
- [SME-round STRAT review crashes on completion](docs/bugs/fixed/sme-review-completion-nameerror.md)
- [Epic creation fails in the shared CI workspace](docs/bugs/fixed/epic-stage-shared-ci-workspace.md)

## Decisions

- [ADR-0001 — Start with a static prototype](docs/decisions/ADR-0001-static-prototype-first.md)
- [ADR-0002 — Use a feature portfolio as the front door](docs/decisions/ADR-0002-feature-portfolio-landing.md)
- [ADR-0003 — Add a minimal full-stack slice](docs/decisions/ADR-0003-minimal-full-stack-slice.md)
- [ADR-0004 — Preserve immutable strategy snapshots](docs/decisions/ADR-0004-immutable-strategy-snapshots.md)
- [ADR-0005 — Use a file-backed lifecycle artifact ledger](docs/decisions/ADR-0005-file-backed-lifecycle-artifacts.md)
- [ADR-0006 — Carry a passing SME review verdict to Jira instead of re-running CI](docs/decisions/ADR-0006-carry-sme-review-verdict.md)

## Notes

- [Session log](docs/notes/session-log.md)
- [Source flow audit](docs/notes/source-flow-audit.md)
- [AI SDLC Front Door proposal](docs/notes/aisdlc-front-door.md)
- [Agent Work Ledger](docs/notes/agentic_work_ledger.md)

## Status Vocabulary

Task state is represented by directory placement:

- `docs/tasks/pending/` — not started
- `docs/tasks/current/` — actively being worked
- `docs/tasks/blocked/` — waiting on an external decision or dependency
- `docs/tasks/done/` — acceptance criteria met and evidence recorded
