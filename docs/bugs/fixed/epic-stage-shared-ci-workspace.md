# Bug: Epic creation fails in the feature's shared CI workspace

## Summary

Two defects stopped the epic stage once a feature had been through the RFE
quality gate:

1. `_ensure_epic_workspace` copied epic-creator's scripts into
   `ci/<feature>/scripts`, which the RFE quality gate had already made a
   symlink to rfe-creator's read-only scripts. The copy failed with
   "Permission denied" (nothing was overwritten).
2. Sandboxed runs always bound and started in the feature's mode workspace,
   ignoring the directory a caller passed. Once the epic stage had its own
   directory, `submit.py --artifacts-dir artifacts` resolved `artifacts/`
   from `ci/<feature>`, found no decomposition review, and skipped the
   strategy ("Review did not pass (or not found)") although the review had
   passed.

## Fix

- The epic stage works in `ci/<feature>/epic`, with its own link to the
  feature's architecture context.
- `_bwrap_prefix` and `_prepare_claude_run` take a working directory inside
  the bound workspace, and `_run_logged_cli_command` passes its `run_dir`;
  the context link in that directory is mounted read-only as well.

## Verification

Breadboard CC-186, 2026-12-09: feature-3 (RHAISTRAT-3) decomposed into four
epics (review 13/14) and `submit.py` created them in Jira with their
dependency links; the ADR-0006 handler test still passes in the image.
