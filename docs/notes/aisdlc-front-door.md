# Proposal: AI SDLC Front Door

**Status:** Draft
**Date:** 2026-08-06

## Summary

Build a new full-stack, hosted, state-aware workspace that gives humans one front door for the RFE and STRAT lifecycle. Users should be able to create, review, correct, approve, and monitor RFEs and STRATs through persistent conversations with agents while seeing the resulting Jira-formatted documents update live.

The front door orchestrates the existing `rfe-creator` and `strat-creator` skills. Humans should not need to install Claude Code, clone repositories, configure Jira credentials, learn skill names, manage local artifacts, or understand label-driven transitions.

The initial implementation should preserve today's operating model: humans provide Staff Engineer / SME Input at the STRAT layer, Jira remains the workflow system of record, and the existing skills remain the execution engine. Over time, the same interface can move humans further "on the loop": humans manage intent, facts, constraints, decisions, and approvals while agents generate and publish downstream artifacts.

## Problem

The AI SDLC is not one simple pipeline. `rfe-creator` and `strat-creator` are collections of skills supporting different workflows: creation, assessment, feasibility analysis, refinement, review, correction, resubmission, and signoff.

Today, humans must understand too much of that internal orchestration:

- which skill applies to the current state;
- which command must run next;
- which document section they may edit;
- which Jira labels permit or block a transition;
- whether Jira, a local file, a CI artifact, or an attachment is authoritative;
- whether a correction belongs in SME Input, the RFE, architecture context, an ADR, or another context source;
- when review findings are advisory and when they are enforced;
- how to install and operate Claude Code and the relevant skills.

Jira compounds the problem. Its description field is being asked to replace both a collaborative document and a process tracker while also serving as structured pipeline input and generated output. It is difficult for users to tell what is human-owned, agent-generated, immutable, stale, or awaiting a decision.

The result is a large PEBKAC surface. Occasional SMEs can easily bypass the intended workflow by editing Jira directly, pasting guidance without local refinement and review, or correcting a generated artifact when the real problem is an upstream input.

## Product Principle

The long-term principle is:

> **Humans edit intent and knowledge; agents edit artifacts.**

The near-term system will not achieve this separation completely because humans are still expected to author STRAT-level SME Input. The front door should nevertheless establish the correct interaction model now:

- humans converse, provide inputs, resolve questions, and approve transitions;
- agents invoke specialized skills, generate artifacts, run reviews, and publish projections;
- Jira records workflow state, ownership, decisions, and approved snapshots;
- repositories remain the governed source for shared architectural and product context.

## Proposed Experience

A user opens the workspace with an intent rather than a skill name:

> Create an RFE for automated upgrade validation.

The coordinator determines the applicable workflow and invokes the relevant `rfe-creator` skills. As the agents work, the workspace presents:

- a persistent, multi-turn conversation;
- concise live activity updates;
- the current Jira-compatible Markdown projection of the RFE;
- review findings and unresolved questions tied to document sections;
- provenance showing which human input or context source supports important claims;
- a preview of changes before anything is published.

The human can answer questions or correct inputs conversationally:

> Disconnected environments are required for GA, but not EA1.

The agents update the structured input, regenerate the RFE, rerun the affected assessments, and show the changed Jira projection. When the human is satisfied, they approve the transition:

> Approve this RFE and create its STRAT.

The coordinator then publishes or updates the RFE in Jira, invokes the applicable STRAT-creation workflow, and opens the resulting STRAT in the same workspace. The user can continue through refinement, SME input, review, CI resubmission, and signoff without learning the underlying command sequence.

The human-facing lifecycle becomes:

```text
Create or open work
        ↓
Converse and provide inputs
        ↓
Watch generated document update live
        ↓
Review findings and resolve decisions
        ↓
Approve the next lifecycle transition
        ↓
Create STRAT / resubmit / sign off / return upstream
```

## One Workspace Across the Lifecycle

### Creating an RFE

The workspace should:

1. Capture the initial business need conversationally or from supplied source material.
2. Invoke the appropriate RFE creation, assessment, feasibility, and correction skills.
3. Stream meaningful progress rather than raw agent reasoning.
4. Render a live Jira-compatible Markdown version of the RFE.
5. Show completeness, feasibility, request-scope, and delivery-scope findings.
6. Ask targeted questions when a human decision is needed.
7. Preserve decisions and their provenance.
8. Preview the Jira change before publishing.

### Approving an RFE and Creating a STRAT

Once the RFE satisfies its gates, the workspace should offer one valid next action: approve it for STRAT creation. Approval should trigger the existing STRAT-creation skills rather than require the user to switch tools or invoke another command.

The transition view should explain:

- which RFE version will become the immutable business-need input;
- which findings remain advisory;
- what Jira issues, links, labels, and local/pipeline artifacts will be created;
- whether any condition requires returning to the RFE instead.

### Refining and Reviewing a STRAT

For a newly created or existing STRAT, the workspace should orchestrate:

```text
pull → SME input → refine → review → inspect/repeat → push or signoff
```

The human should see the workflow as a single review session rather than a series of skills. The workspace should provide:

- a dedicated human-owned Staff Engineer / SME Input area;
- conversation with a coordinator that routes questions to specialist agents;
- the generated Strategy section alongside the immutable Business Need;
- before/after refinement diffs;
- feasibility, testability, scope, architecture, and consistency findings;
- disagreements between reviewers;
- explicit blocking decisions and the person or role expected to resolve them;
- the one currently valid publication action.

### Correcting Shared Context

Some problems discovered during RFE or STRAT work do not belong in issue-specific SME Input. The front door should help classify a correction:

| Correction | Likely destination |
|---|---|
| One-off implementation guidance for this STRAT | Staff Engineer / SME Input |
| Incorrect or missing description of current architecture | `opendatahub-io/architecture-context` |
| Durable architectural decision, constraint, or rationale | `opendatahub-io/architecture-decision-records` |
| Incorrect ownership or component mapping | software catalog/context source |
| Product requirement or business-need error | source RFE or product context |
| Repeated generation/review failure | skill, prompt, rubric, or workflow repository |

For repository-level corrections, the workspace should guide the user through the relevant creation skill or helper, draft the change in a sandbox, and show:

- the proposed repository diff;
- why that repository is the appropriate source;
- affected RFEs and STRATs;
- before/after generated outputs and review results;
- new and resolved contradictions;
- PR checks, reviews, and merge status as live activity.

Publishing shared context remains governed: agents may draft and test changes, but opening or approving a PR requires an explicit authorized action.

## Interface Model

The front door should behave as an issue- and lifecycle-scoped collaborative workspace, not as a command launcher. A useful layout would contain four persistent areas:

### Conversation

Multi-turn interaction with a coordinator agent. Humans ask questions, challenge assumptions, provide facts, request alternatives, and resolve decisions without choosing a specialist skill.

### Document

The current RFE or STRAT projection, rendered in the form that will appear in Jira. Human-owned inputs and generated outputs must be visually distinct. Findings should link to the sections they concern.

### Activity

Live, concise events such as:

- `RFE feasibility analysis completed: 3 risks identified.`
- `Strategy regenerated from new SME input.`
- `Consistency review found one blocking conflict.`
- `Waiting for PM decision: disconnected support at EA1 or GA?`
- `Architecture-context preview changed 6 affected strategies.`

Raw chain-of-thought and low-level tool chatter should not be exposed.

### Decisions

A durable ledger of open questions, accepted decisions, rejected proposals, approvals, provenance, and downstream effects. Conversation becomes a governed change only when it is captured as a confirmed input or decision.

### Current User

Reserve the top-right area of the application shell for the current user's display name and identity menu. In production, identity will come from organizational SSO. Authentication does not need to be implemented in the initial prototype, but the interface and application state must not assume an anonymous or single-user system.

During early development, the application may use a clearly marked mock user. The mock identity should flow through the same internal actor model that SSO will eventually populate so conversations, decisions, approvals, and audit events already record who performed an action.

## Coordinator and Specialist Skills

The front door should introduce a coordinator layer that owns workflow state and transition policy. Existing skills retain specialized responsibility.

```text
Human intent
     ↓
Front-door coordinator
     ├── RFE creation and assessment skills
     ├── RFE feasibility and correction skills
     ├── STRAT creation and refinement skills
     ├── STRAT specialist reviewers
     ├── Jira state and publication tools
     ├── architecture/context repository helpers
     └── impact-analysis and preview services
     ↓
Current state + one valid next action
```

The coordinator must not merely rename the existing commands. It must:

- derive state from Jira, artifacts, reviews, and repository versions;
- select and sequence skills automatically;
- enforce transition policy;
- preserve context across sessions;
- route agent questions to the correct human role;
- prevent stale or incomplete output from being published;
- explain why an action is blocked and how to resolve it.

## State and Authority Model

Every displayed field or section should declare its authority class:

- **Human input:** business intent, SME guidance, answers, approvals.
- **Authoritative context:** facts and decisions from governed repositories.
- **Generated projection:** RFE text, STRAT text, reviews, Jira descriptions, and proposed PR patches.
- **Workflow state:** Jira status, labels, ownership, gates, and publication history.

The workspace should maintain a versioned session record containing:

- source inputs and their versions;
- human decisions and identity;
- skills and models invoked;
- generated artifact versions;
- review results;
- pending and completed external actions;
- the Jira or PR revision last observed and published.

## Identity and Authorization

The production application is expected to use organizational SSO for authentication. Although SSO integration is deferred, the system should be designed around an authenticated actor from the beginning.

The identity model should accommodate:

- a stable user identifier supplied by the identity provider;
- display name and username for the application shell;
- email when available and appropriate;
- group or role claims for future authorization decisions;
- attribution of messages, input changes, decisions, approvals, Jira actions, and repository actions;
- service-agent identities distinct from human identities.

Authorization policy can be implemented later, but consequential actions should already pass through a central policy boundary rather than embedding permission assumptions in individual UI components or skills. Future policy may distinguish who can draft, approve an RFE, create a STRAT, sign off, open a context PR, or authorize publication.

The initial prototype should:

- show the mock/current username in the top-right corner;
- attach that identity to all user-originated events;
- expose a replaceable authentication boundary suitable for SSO integration;
- avoid storing Jira or repository credentials in the browser;
- make no claim that the mock identity provides real security.

Direct edits made outside the workspace should be detected as drift. The system should not silently overwrite them. It should offer to import the change as a proposed input, reconcile it, or require explicit human resolution.

## Guardrails

The initial front door should add enforcement that the current skill-by-skill workflow lacks:

- Do not allow push or signoff against stale Jira or context revisions.
- Require refine after SME Input changes.
- Require review against the exact refined version being published.
- Block signoff on invalid or incomplete review data.
- Surface scope and consistency conflicts before publication.
- When policy prohibits splitting a STRAT, route unresolved delivery-scope problems back to RFE reconsideration.
- Require confirmation before Jira writes, PR creation, merge, signoff, or other consequential transitions.
- Keep an audit trail connecting each published change to its inputs and approval.

These controls should be enforced by the coordinator or backend, not left solely as instructions in a human guide.

## Initial Scope

The first release should support two connected journeys.

### Journey A: Create RFE Through STRAT Creation

1. Start a new RFE conversation.
2. Generate and live-preview Jira Markdown.
3. Run RFE assessment and feasibility workflows.
4. Resolve agent questions and regenerate.
5. Approve and publish the RFE.
6. Trigger STRAT creation from the approved RFE.
7. Continue in the STRAT workspace.

### Journey B: Review an Existing STRAT

1. Open a STRAT key.
2. Reconstruct its current Jira, CI, review, and artifact state.
3. Add or revise SME Input.
4. Automatically refine and review locally.
5. Show diffs, findings, and required decisions live.
6. Push for CI re-evaluation or sign off when permitted.

Shared-context correction routing should initially provide classification, guidance, and draft previews. Full multi-repository impact analysis and PR lifecycle management can follow incrementally.

## Non-Goals for the Initial Release

- Replacing Jira as the system of record.
- Rewriting all existing RFE and STRAT skills.
- Allowing direct human editing of generated RFE or Strategy output without mapping the change to an input.
- Automatically merging shared-context changes.
- Automatically resolving disagreements between reviewers or authoritative sources.
- Exposing raw multi-agent reasoning or requiring users to select individual agents.
- Supporting every context repository on day one.
- Implementing production SSO, role mapping, or complete authorization policy. The prototype must account for them structurally and visibly, but may use a mock authenticated user.

## Delivery Phases

### Phase 1: State-Aware STRAT Review Front Door

- Open an existing STRAT by key.
- Show Jira state, SME Input, generated strategy, reviews, and diffs.
- Provide persistent conversation and live agent activity.
- Orchestrate refine and review automatically.
- Guard push and signoff using artifact version and review checks.

This phase replaces the most error-prone installation and command-sequencing burden while preserving the current human-review model.

### Phase 2: Conversational RFE Creation and Handoff

- Start a new RFE in the workspace.
- Invoke RFE creation, assessment, feasibility, and correction workflows.
- Render live Jira Markdown.
- Publish after explicit approval.
- Trigger STRAT creation and carry the session into STRAT refinement.

### Phase 3: Shared-Context Corrections and Impact Preview

- Classify corrections by authoritative destination.
- Draft architecture-context and ADR changes.
- Run sandboxed downstream regeneration.
- Show affected artifacts and before/after results.
- Create and monitor governed PRs.

### Phase 4: Input-Driven Lifecycle Control

- Treat Jira descriptions and repository patches increasingly as generated projections.
- Expand provenance and impact graphs across the full RFE-to-delivery lifecycle.
- Allow humans to supervise portfolios of agent work, intervening primarily through input and decision changes.

## Success Measures

The front door should be evaluated on human effort and workflow integrity, not only generation quality:

- time from initial RFE intent to approved RFE;
- time from approved RFE to signed-off STRAT;
- number of manual commands and environment setup steps required;
- percentage of SME changes processed through refine and review before publication;
- number of direct Jira edits detected outside the governed flow;
- refine/review iterations per STRAT;
- percentage of agent questions resolved without leaving the workspace;
- number of corrections routed from one-off SME Input into reusable shared context;
- stale pushes, skipped reviews, and invalid signoffs prevented;
- user-reported clarity about current state and next action.

## Open Questions

1. Where should the new application be hosted, and how should users enter it from Jira and the static reporting dashboard?
2. What backend should own durable conversation, workflow, and artifact state?
3. Which actions require individual confirmation, and which may be pre-authorized by role or project?
4. How should concurrent human collaborators and conflicting decisions be reconciled?
5. What is the minimum structured input model needed to regenerate RFE and STRAT projections reliably?
6. How should external Jira edits be imported without making Jira the collaborative authoring surface again?
7. Which context repository should be integrated first after SME Input: architecture-context, ADRs, or the software catalog?
8. How much impact analysis can be performed cheaply enough for interactive previews?
9. Which SSO protocol, identity claims, groups, and application roles will be available in the deployment environment?

## Relationship to Existing Proposals

- `human-first-strat-pathway.md` explores direct human authorship of Strategy output. This proposal instead makes input-driven agent collaboration the primary interface while allowing multiple authoring policies behind the coordinator.
- `context-repo-governance.md` defines where different corrections belong. The front door operationalizes those routing rules.
- `dashboard-sme-and-loop-metrics.md` identifies metrics that should become observable in the workspace and its success reporting.
- `contradiction-reconciliation-pass.md` provides a downstream review capability that the front door can surface as decisions and hard gates.

## Recommendation

Prototype the front door as a new full-stack application, beginning with the existing-STRAT review journey while designing the state model around the complete RFE → STRAT lifecycle. The current Strat Creator dashboard remains a separate, static reporting surface; the new application may consume or link to its data, but should not be implemented as an extension of it. The prototype should prove four things early:

1. a user can interact through intent and conversation rather than skill names;
2. the Jira-formatted document updates live as inputs change;
3. the coordinator can enforce refine/review/version ordering before publication;
4. an approved RFE can transition directly into STRAT creation without leaving the workspace.

If those properties work, the interface can absorb additional context repositories and lifecycle workflows without exposing their orchestration complexity to humans.
