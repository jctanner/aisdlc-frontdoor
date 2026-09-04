# Bug: EPIC Tab Resets to RFE

## Summary

Selecting the EPICs decomposition tab sometimes appeared to reload the feature
and return to the RFE tab.

## Reproduction

1. Open a feature with a linked STRAT.
2. Select `EPICs · decomposition`.
3. Observe the route change and selected primary tab.

## Expected

The route retains `mode=epic`, the EPIC content remains selected, and changing
tabs does not refetch the feature.

## Actual

The route builder mapped every mode other than STRAT to `mode=rfe`. Query-string
changes also cleared and refetched the selected feature, producing a visible
reload.

## Resolution

- Preserve all supported modes (`rfe`, `strat`, and `epic`) in workspace URLs.
- Reload feature data only when the routed resource changes, not when the mode
  or lifecycle-step query parameters change.

## Status

Fixed
