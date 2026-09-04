# Task: Generalize Lifecycle Artifact Snapshots

## Goal

Replace embedded STRAT-only snapshots with a file-backed, feature-level
artifact ledger spanning the RFE, STRAT, and EPIC lifecycle.

## Acceptance Criteria

- [x] Snapshot content is stored as immutable Markdown or JSON files.
- [x] A manifest records lifecycle, stage, hash, timestamp, path, and bounded
      metadata for every snapshot.
- [x] Changed content creates a new version; unchanged content is deduplicated.
- [x] RFE, STRAT, and EPIC lifecycle artifacts are captured.
- [x] Embedded STRAT snapshots migrate without losing recoverable content.
- [x] Feature JSON does not embed snapshot Markdown or agent stdout.
- [x] Snapshot list and detail APIs support lazy artifact loading.
- [x] STRAT artifact tabs use the generalized snapshot API.
- [x] Backend validation, frontend build, and browser verification pass.

## Status

Done

## Verification

- Python compilation and backend import passed.
- Temporary-workspace validation proved identical content deduplicates and
  changed content creates a distinct immutable file and manifest entry.
- Migrated `feature-1` exposes 6 RFE, 7 STRAT, and 4 EPIC snapshot versions.
- Manifest validation confirmed no raw or parsed agent stdout is embedded.
- Feature JSON validation confirmed embedded STRAT snapshots were removed.
- Frontend production build passed.
- Playwright traversed all five STRAT views and loaded artifact details through
  the snapshot API. The unavailable pre-migration initial review remains
  explicit rather than being reconstructed from later content.
