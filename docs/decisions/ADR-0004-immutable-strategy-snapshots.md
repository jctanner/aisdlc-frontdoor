# ADR-0004: Preserve Immutable Strategy Snapshots

## Status

Superseded by ADR-0005

## Context

The feature workspace needs to revisit the initial RFE-derived strategy,
initial agent refinement and review, SME input, post-SME refinement and review,
and final sign-off. The current `strategy_markdown`, `refine`, and `review`
fields are mutable and cannot faithfully represent earlier stages.

## Decision

Record bounded, immutable snapshot objects under `strat.snapshots` when a
strategy crosses a lifecycle boundary. Snapshots contain artifact content,
review conclusions, provenance, and capture time. They do not copy raw or
parsed agent stdout; execution history remains a separate concern.

Existing features are backfilled only from artifacts whose provenance is
clear. Missing historical stages remain explicitly unavailable.

## Consequences

Positive:

- Lifecycle tabs can display historically accurate artifacts.
- Later refinement cannot silently rewrite an earlier view.
- Review and sign-off evidence remains attached to its strategy version.

Negative:

- Feature metadata becomes larger because bounded Markdown is duplicated.
- Existing features cannot recover snapshots that were never retained.
