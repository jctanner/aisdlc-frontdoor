# Task: Define the State and Authority Model

## Goal

Specify the durable entities, version relationships, authority classes, and transition guards required by the coordinator.

## Questions to Resolve

- What is the minimum structured input model that can regenerate RFE and STRAT projections?
- Which revisions must be compared before push or signoff?
- How are Jira edits detected, imported, and reconciled?
- Which decisions are blocking, advisory, or informational?
- What actor and service-agent identity fields are required?

## Acceptance Criteria

- [ ] Entity and revision model documented.
- [ ] Authority classes documented.
- [ ] State transition table documented.
- [ ] Stale-write and external-drift behavior documented.
- [ ] Model reviewed against both initial journeys.

## Related

- `docs/notes/aisdlc-front-door.md`
- `docs/decisions/ADR-0001-static-prototype-first.md`
