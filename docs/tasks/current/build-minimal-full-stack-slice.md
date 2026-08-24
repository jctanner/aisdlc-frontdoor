# Task: Build the Minimal Full-Stack Slice

## Goal

Replace the browser-only state simulation with a small FastAPI API and a React
/ PatternFly client so dynamic workflow behavior can be evaluated.

## Acceptance Criteria

- [x] FastAPI exposes feature listing, feature creation, feature detail, and STRAT lookup.
- [x] The API exposes RFE and STRAT workflow actions with in-memory state.
- [x] React/PatternFly renders the searchable feature portfolio.
- [x] Create feature posts a new RFE-backed feature to the API.
- [x] RFE and STRAT actions update the selected feature and activity state.
- [x] STRAT cloning is gated on Target Version plus `rfe-creator-autofix-rubric-pass`.
- [x] Local RFE assessment writes inputs/results under `./workspace` through the Claude Code CLI and checked-out `assess-rfe` plugin.
- [x] Assessment progress is visible in a live right-side log and correction/reassessment state.
- [x] Vite proxies API requests during local development.
- [x] Backend compile and frontend production build pass.
- [ ] The team has reviewed the API state model and selected persistence boundaries.

## Files

- `src/backend/main.py`
- `src/backend/requirements.txt`
- `src/frontend/package.json`
- `src/frontend/src/App.jsx`
- `src/frontend/src/styles.css`
- `src/frontend/vite.config.js`

## Notes

The backend is intentionally in-memory and mock-data-backed. It must not imply
that the current API is the final Jira or agent orchestration boundary.
