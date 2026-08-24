# Agent Guide

This repository uses a filesystem-native work ledger. Project state must remain
understandable from the repository without relying on chat history.

## Start Here

Before changing the project:

1. Read `PLAN.md` for the current milestone, active work, and decisions.
2. Read the relevant task file under `docs/tasks/`.
3. Read related ADRs under `docs/decisions/` and durable notes under
   `docs/notes/`.

Do not treat `PLAN.md` as the complete specification. It is an index into the
ledger.

## Work Ledger

Every meaningful unit of work belongs in its own Markdown task file. Task state
is represented by location:

- `docs/tasks/pending/` — not started
- `docs/tasks/current/` — in progress
- `docs/tasks/blocked/` — waiting on an external decision or dependency
- `docs/tasks/done/` — acceptance criteria met and evidence recorded

Move the task file when its state changes, update its status and notes, and keep
the links in `PLAN.md` synchronized. Record discoveries and verification evidence
in the task file before moving it to `done/`.

When implementation reveals additional work, create a task rather than leaving
it only in chat or a code comment. Record bugs under `docs/bugs/open/` and move
them to `docs/bugs/fixed/` or `docs/bugs/wontfix/` when resolved. Create these
directories when the first bug is recorded.

## Decisions and Durable Context

Architectural decisions belong in `docs/decisions/` as ADRs. Add or update an
ADR when work changes an architectural boundary, dependency, data authority,
security model, or other decision with lasting consequences.

Use `docs/notes/session-log.md` for concise handoff context: completed work,
discoveries, new artifacts, and the next useful action. Never rely on chat as
the only record of a decision or unresolved issue.

## Repository Layout

- `src/backend/` — FastAPI API and agent runner
- `src/frontend/` — React/Vite application
- `prototype/` — dependency-free static prototype
- `scripts/` — repository utilities
- `docs/` — work ledger, milestones, decisions, and notes
- `checkouts/` — ignored external repositories populated locally
- `workspace/` — ignored runtime state and generated artifacts

Do not commit `.env`, credentials, `workspace/`, generated logs, dependency
directories, or anything under `checkouts/`. Keep `.env.example` limited to safe
defaults and obvious placeholders.

## Development and Verification

Run the full development stack from the repository root with:

```bash
make dev
```

Run individual services with `make backend` or `make frontend`.

For frontend changes, run:

```bash
npm --prefix src/frontend run build
```

For backend changes, at minimum compile the changed modules:

```bash
python -m py_compile src/backend/main.py src/backend/agent_runner.py
```

Run relevant tests when the affected component supplies them. Record the exact
checks and results in the active task. Do not mark work complete when acceptance
criteria are unmet or verification has not been recorded.

## Working Conventions

- Preserve the separation between human/local state in `workspace/local/` and
  CI-simulation state in `workspace/ci/`.
- Keep project-root path handling valid from the nested `src/backend/` layout.
- Update documentation and root-level commands whenever paths or setup change.
- Do not edit ignored external checkouts as a substitute for changing an
  upstream dependency.
- Keep changes scoped to the active task and preserve unrelated user work.

The detailed rationale and reusable templates for this workflow are in
`docs/notes/agentic_work_ledger.md`.
