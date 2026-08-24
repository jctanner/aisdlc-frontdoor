# ADR-0001: Start with a Static Prototype

## Status

Accepted for M1

## Context

The AI SDLC Front Door proposal spans a coordinator, durable conversation state, Jira projections, specialist skills, repository context, identity, authorization, and publication guards. This repository currently has no application scaffold. Choosing production infrastructure before validating the interaction model would slow feedback and make design assumptions expensive to change.

## Decision

Build M1 as a dependency-free static browser prototype in `prototype/`. Use deterministic mock state and explicit simulated transitions to exercise the two intended journeys:

- existing STRAT review, as the primary first phase;
- conversational RFE creation and handoff, as a connected secondary path.

Keep domain/state questions in ledger tasks and do not encode the mock data as a claimed backend contract.

## Consequences

Positive:

- The design can be reviewed immediately.
- No credentials, service startup, or dependency installation is needed.
- Layout, terminology, and transition language can change cheaply.
- The prototype creates a concrete target for later state and API design.

Negative:

- Nothing is durable between page loads.
- Buttons simulate coordinator behavior and external actions.
- Accessibility, identity, and authorization are only represented visually.
- Mock data may conceal integration complexity.

## Follow-up

Before adding real agent or Jira integration, complete `define-state-authority-model.md`, add domain fixtures, and choose the backend boundary.
