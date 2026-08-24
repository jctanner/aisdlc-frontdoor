# ADR-0003 — Add a Minimal Full-Stack Slice

**Status:** Accepted for the next prototype iteration

## Context

The static prototype made the RFE-first interaction model visible, but browser
state was local to the page and could not demonstrate real workflow transitions
or a backend boundary. The next useful design question is how the portfolio,
unified workspace, and workflow actions feel when state comes from an API.

## Decision

Add a deliberately small full-stack slice:

- FastAPI owns a mock feature/RFE/STRAT state model and action endpoints; newly
  created RFE drafts are persisted under `./workspace`.
- React and PatternFly render the portfolio and unified workspace.
- Vite proxies `/api` to FastAPI during local development.
- Local RFE assessment uses the Claude Code CLI with the checked-out
  `assess-rfe` plugin loaded through `--plugin-dir`; Vertex configuration comes
  from `.env`, and the agent working directory is `./workspace`.
- The first action set covers RFE intent/review/submission, RFE-to-STRAT
  submission gating by Target Version plus `rfe-creator-autofix-rubric-pass`,
  RFE-to-STRAT cloning, SME input, strategy regeneration, and CI re-evaluation.
- Jira integration, authentication, agent invocation, and durable conversations
  remain explicitly out of scope. Draft persistence is intentionally limited to
  the local prototype workspace.

This is a workflow probe, not yet a production architecture. The API shape is
intended to expose the state and authority boundaries that need to be validated
before choosing storage or integration patterns.

## Consequences

- UI actions now produce observable state transitions shared by the page.
- The backend boundary is testable independently of the frontend.
- The prototype gains real dependency installation and build steps.
- Mock fixture state still resets with FastAPI, while saved local drafts are
  reloaded from the workspace. The next iteration must choose external-system
  synchronization boundaries.
