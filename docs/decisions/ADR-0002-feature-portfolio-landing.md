# ADR-0002 — Use a Feature Portfolio as the Front Door

**Status:** Accepted for the prototype

## Context

An RFE and its initial STRAT are two views of the same feature lifecycle. A
product manager may review either artifact, but STRAT work begins by cloning an
approved RFE; a STRAT is never authored independently from a blank form.

Starting on an action-specific screen makes that relationship harder to see
and gives “create STRAT” the wrong meaning. The front door should also make it
easy to resume existing work by feature, ticket, and current state.

## Decision

The initial landing page is a feature portfolio table with one row per feature.
Each row shows the feature title, RFE key, STRAT key when present, current state,
and the next action. Selecting a row opens the unified workspace with the
appropriate intent already selected.

The primary creation action is `Create feature`. It opens the RFE-first flow:

```text
feature intent → RFE review → RFE submission → initial STRAT clone → STRAT refinement
```

`Review STRAT` remains available as a workspace mode, but it begins with
searching or selecting a `RHAISTRAT-*` ticket. It does not imply direct STRAT
creation.

## Consequences

- The product model is visible before the user enters a workflow.
- Resuming work is organized around a feature rather than an isolated ticket.
- RFE creation remains the only blank-slate creation path.
- The prototype needs joined feature/RFE/STRAT fixtures before it can use live data.
- A later backend must define how feature rows are derived from Jira links,
  especially the RFE-to-STRAT Cloners relationship.
