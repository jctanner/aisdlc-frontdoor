# Bug: Feature reads fail with 500 after an RFE is cloned into a STRAT

## Summary

A feature created from the RFE path stores `"epics": null` (no STRAT key
yet). As soon as STRAT creation assigns a key, every `GET
/api/features/<id>` runs `_refresh_epic_state`, whose
`item.setdefault("epics", {...})` returns the stored `None`, and
`epics.get("submission")` raises `AttributeError`. The feature workspace can
no longer be opened.

## Reproduction

Create a feature, assess, prepare, review and submit the RFE, set its Target
Version, pass the quality gate, then `clone_strat`. The first read after the
STRAT key is assigned returns 500.

Found while deploying frontdoor on Breadboard (CC-186, 2026-12-09).

## Fix

`_refresh_epic_state` treats a missing or `None` `epics` value as
`{"status": "not_started"}` and stores it back on the feature.

## Verification

`python -m py_compile src/backend/main.py src/backend/agent_runner.py`; the
same feature's reads returned 200 again after redeploying with the fix.
