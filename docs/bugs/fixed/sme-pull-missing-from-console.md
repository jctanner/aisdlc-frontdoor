# Bug: SME Pull Missing from Console History

## Summary

The STRAT run selector omitted the `strategy-pull` job associated with the SME
input stage.

## Expected

Users can revisit the pull that populated the human/local STRAT workspace and
inspect its output alongside refinement, review, and push.

## Actual

The backend retained only the pull result summary, and the frontend run mapping
did not include `strat.pull`.

## Resolution

- Include `strat.pull` in the STRAT run selector.
- Fall back to a retained run summary when parsed output is unavailable.
- Capture raw and parsed output callbacks for future SME-stage pulls.

The pull performed internally during sign-off remains part of the sign-off
console stream because sign-off is currently one combined action.

## Status

Fixed
