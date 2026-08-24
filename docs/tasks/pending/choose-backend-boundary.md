# Task: Choose the First Backend Boundary

## Goal

Select the smallest service boundary that can make conversation, session state, and coordinator transitions durable after the static design stabilizes.

## Options to Compare

- Flask or FastAPI service with file-backed prototype state.
- A small TypeScript service with a browser-first UI.
- Existing platform service integration through a thin adapter.

## Acceptance Criteria

- [ ] Hosting and local development constraints captured.
- [ ] Authentication boundary supports the current mock actor and future SSO.
- [ ] Agent invocation boundary is explicit.
- [ ] Jira and repository credentials remain server-side.
- [ ] Decision includes migration path from the static prototype.
