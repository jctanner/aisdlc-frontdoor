# ADR-0006: Carry a Passing SME Review Verdict to Jira Instead of Re-running CI

## Status

Accepted (2026-12-09)

## Context

After Staff Engineer / SME input, the portal refines and reviews the strategy
locally, pushes it to Jira, and then ran a simulated CI re-evaluation that
refined and reviewed it again. `strategy-push` removes the Jira verdict label,
so sign-off had to wait for that second round.

Two rounds make sense when an author's workstation and a scheduled CI pipeline
are separate actors and CI cannot trust the author's environment. In a
centrally hosted portal, both rounds run in the same service, with the same
pinned plugins, model and rubric, on the same content. The second round adds
about one refine and one review of latency, and its refine can rewrite a
strategy that has just passed.

## Decision

A passing SME-round review is published as the strategy's Jira verdict when
it is pushed, and the CI re-evaluation is skipped, if and only if the pushed
strategy is the reviewed one:

- When the SME-round review passes, the portal records the SHA-256 of the
  local strategy body (frontmatter excluded).
- After `strategy-push`, the portal recomputes that hash. If it matches, it
  attaches the review file, posts a summary comment with provenance
  (strategy and review hashes, model, plugin commits), sets
  `strat-creator-rubric-pass` (removing `strat-creator-needs-attention`),
  reads the labels back, and moves the STRAT to Ready for sign-off.
- If the hash differs, the review is not a current pass, or publication
  fails, the STRAT goes to Awaiting Jira review and the CI re-evaluation runs
  as before. A later CI result always supersedes a carried verdict.

The lifecycle shows the CI re-evaluation as skipped when a verdict was
carried.

## Consequences

- One refine/review round fewer per SME iteration.
- The Jira verdict is authorized by the portal's SME-round review, not by a
  separate CI run. Provenance on the comment records what was reviewed.
- STRATs edited in Jira after the push, or created outside the portal, still
  need the CI path. Since the Jira sync status (2026-12-10) the portal detects
  Jira-side edits after a push and shows "Jira changed" on the STRAT. Its
  Sync action pulls the edited strategy, clears the carried verdict label in
  Jira and returns the STRAT to CI re-evaluation. Sign-off pulls and pushes
  the final content.
