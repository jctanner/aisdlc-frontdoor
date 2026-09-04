# Task: Add Lifecycle Step Tabs

## Goal

Make each workflow step group directly revisitable from the center workspace,
especially the human-owned STRAT SME input stage.

## Acceptance Criteria

- [x] Each RFE, STRAT, and EPIC lifecycle tab shows its relevant step groups.
- [x] Selecting a step-group tab updates the main content and left lifecycle rail.
- [x] Selecting a lifecycle item in the left rail updates the center tabs.
- [x] Completed SME input remains directly accessible.
- [x] Frontend build and browser verification pass.

## Files Likely Involved

- `src/frontend/src/App.jsx`
- `src/frontend/src/styles.css`

## Status

Done

## Verification

- `npm --prefix src/frontend run build` passed.
- Playwright verified the STRAT step tabs: Initial strategy, SME input,
  CI re-evaluation, and Sign-off.
- Selecting SME input selected the matching left-rail step and displayed the
  saved 3,040-character input before the generated strategy.
