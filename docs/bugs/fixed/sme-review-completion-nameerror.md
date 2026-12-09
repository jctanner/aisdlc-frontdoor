# Bug: SME-round STRAT review crashes on completion (`_strip_frontmatter`)

## Summary

`_run_strategy_phase_job` called `_strip_frontmatter`, which exists only in
`agent_runner.py` and is not imported into `main.py`. Every human/local
(SME-round) review therefore raised `NameError` right after the review
finished, before the feature's state was updated. The orphaned-review
recovery on the next read then marked the review passed from its artifact, so
the flow appeared to work, but nothing after the failing line ran: the
`sme_refined_reviewed` snapshot was not captured, and ADR-0006's reviewed-
content hash would never have been recorded.

## Fix

Use `main.py`'s own `strip_frontmatter`.

## Verification

Found by the ADR-0006 handler test in the built image (Breadboard CC-186,
2026-12-09); with the fix, the SME review records its strategy hash and the
push carries the verdict.
