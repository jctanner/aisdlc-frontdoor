# Bug: Snapshot history lost; "Initial strategy" shows "Snapshot unavailable"

## Summary

Each feature's `snapshots/manifest.json` is read and rewritten on every
feature read (snapshot backfill) and by background agent tasks. Writes were
in place and unserialized, and `_snapshot_manifest` treated an unreadable
manifest as empty. A read that overlapped a write saw truncated JSON, started
a fresh manifest, and the next capture saved it, dropping every earlier entry.
The snapshot files stayed on disk but were no longer listed.

A second effect hid the real initial strategy even without data loss: every
backfill captured a "recovered" initial-strategy snapshot holding only the
source RFE. Its content differs from the clone-time snapshot, so it was
appended as the newest entry and the UI showed it instead of the real one.

## Reproduction

Found on Breadboard (CC-186, 2026-12-09): feature-3's manifest was rewritten
at 21:40:53 UTC while a driver polled the feature every 15 seconds during a
STRAT run. All entries before that time disappeared, and the STRAT
"Initial strategy" view showed "Snapshot unavailable", then a recovered
RFE-only copy.

## Fix

- Manifest reads and read-modify-writes hold one process-wide lock, and the
  manifest is replaced atomically (temporary file + `os.replace`).
- A missing manifest starts empty; an unreadable one raises instead of being
  replaced.
- Backfill recovers an initial-strategy snapshot only when none exists.
- The UI prefers a snapshot captured when the step ran over a recovered one.

## Verification

`python -m py_compile src/backend/main.py src/backend/agent_runner.py`; the
image build ran `vite build`. feature-3's manifest was re-indexed from the
files on disk (27 entries restored, duplicates skipped) and the Initial
strategy view shows the clone-time snapshot again.
