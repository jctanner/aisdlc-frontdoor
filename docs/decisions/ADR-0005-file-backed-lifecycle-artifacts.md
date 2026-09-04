# ADR-0005: Use a File-Backed Lifecycle Artifact Ledger

## Status

Accepted

## Context

RFE, STRAT, and EPIC artifacts all evolve through human and agent
transformations. Embedding STRAT-only Markdown snapshots in `feature.json`
does not cover the lifecycle and inflates every feature response.

## Decision

Store immutable artifact content beneath each feature's ignored workspace:

```text
workspace/local/<feature>/snapshots/
  manifest.json
  rfe/
  strat/
  epics/
```

The manifest records stable IDs, lifecycle, stage, capture time, content hash,
media type, artifact path, bounded metadata, and provenance links. Repeated
captures with unchanged content are deduplicated; changed content creates a
new immutable version.

Feature APIs expose lightweight snapshot metadata separately from a lazy
snapshot-detail endpoint. Raw and parsed agent output remains outside the
artifact ledger.

## Consequences

Positive:

- All lifecycle artifacts share one provenance model.
- Markdown and JSON remain independently inspectable.
- Feature payloads avoid embedded historical documents.
- Retries can preserve multiple artifact versions.

Negative:

- Snapshot writes and manifest updates must remain coordinated.
- Consumers need an additional request to load artifact content.
