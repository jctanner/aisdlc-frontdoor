# Task: Add Agent Run History to the Feature Workspace

## Goal

Let users traverse the Claude console sessions retained across the RFE, STRAT,
and EPIC lifecycle groups without losing the live view of the current run.

## Acceptance Criteria

- [x] The console lists retained agent runs for the selected lifecycle tab.
- [x] Selecting a run displays its parsed or raw output.
- [x] Historical output is visually distinct from the latest run.
- [x] Switching lifecycle tabs selects that group's latest run.
- [x] Live output continues to follow a running session.
- [x] Frontend build and browser verification pass.

## Files Likely Involved

- `src/frontend/src/App.jsx`
- `src/frontend/src/styles.css`

## Status

Done

## Notes

This first slice exposes the distinct lifecycle-run objects already retained in
feature state. Preserving multiple attempts of the same action will require an
append-only backend execution-run model in a follow-up task.

Verification:

- `npm --prefix src/frontend run build` passed.
- Playwright opened `RHAIRFE-2`, found six STRAT runs, selected the historical
  Create strategy run, displayed the Historical state, and returned to latest.
- The EPIC tab correctly exposes the single combined run currently retained by
  backend feature state.
