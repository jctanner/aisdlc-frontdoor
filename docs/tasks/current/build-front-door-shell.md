# Task: Build the First Front-Door Shell

## Goal

Provide a clickable, dependency-free workspace that makes the proposed RFE/STRAT interaction model tangible enough for design iteration.

## Context

The repository starts empty. The front door proposal calls for a conversation, generated Jira projection, activity stream, decisions ledger, visible identity, and one valid next action. A static browser prototype is the fastest way to test the layout and language.

## Acceptance Criteria

- [x] Responsive application shell exists.
- [x] A feature portfolio is the default view.
- [x] `Create feature` starts the RFE-first journey.
- [x] A feature row opens the unified RFE/STRAT workspace.
- [x] Existing STRAT review mode is represented as the connected second path.
- [x] RFE input fields reflect the checked-out creation template and source questions.
- [x] STRAT exposes a separate Staff Engineer / SME Input area.
- [x] Mock user identity is visible and attached to user-originated activity in the UI.
- [x] SME input can be submitted in the browser.
- [x] Regeneration and guarded publication transitions are represented.
- [x] No external service or build dependency is required.
- [x] At least one design review has produced follow-up changes.

## Files

- `prototype/index.html`
- `prototype/styles.css`
- `prototype/app.js`
- `README.md`

## Notes

This is intentionally a simulation. It must not imply that browser state is durable, that the mock identity is secure, or that buttons perform Jira writes.
