# M1 — Clickable Front-Door Prototype

## Goal

Create a fast visual prototype that lets us test the front-door interaction model before selecting a backend, agent runtime, or production hosting approach.

## Scope

- Start from a feature portfolio that joins an RFE and its STRAT, then create an RFE through a single workspace and hand it into STRAT creation.
- Review an existing STRAT through the same workspace.
- Show workflow state, human-owned inputs, generated document, conversation, activity, and decisions together.
- Demonstrate SME input changing the generated projection.
- Demonstrate the guarded path from review to push/signoff.
- Keep identity visible through a replaceable mock actor.
- Keep the feature portfolio as the default journey, with `Create feature` starting RFE creation and STRAT review as a connected path.

## Acceptance Criteria

- [x] A user can open the prototype without installing project dependencies.
- [x] The four persistent workspace areas are visible: conversation, document, activity, and decisions.
- [x] Human-owned input and generated projection are visually distinct.
- [x] At least one state transition changes the available next action.
- [x] The prototype communicates that external writes require confirmation.
- [x] A feature row opens the unified RFE/STRAT workspace, while `Create feature` starts a new RFE.
- [ ] Design feedback is captured as follow-up tasks.
- [ ] The state model is documented independently of the mock UI.

## Evidence

- `prototype/index.html`
- `prototype/styles.css`
- `prototype/app.js`

## Exit Criteria

Move this milestone to done when the team has reviewed the interaction model and recorded the next design decisions. Do not treat mock interactions as evidence that Jira, agents, or authorization are integrated.
