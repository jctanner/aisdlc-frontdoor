# Task: Persist Agent Run Attempts

## Goal

Preserve an append-only history of every agent execution attempt, including
retries of the same lifecycle action, and make each run independently
addressable from the feature workspace.

## Acceptance Criteria

- [ ] Starting an agent action creates a stable run identifier and metadata.
- [ ] Repeating an action appends a run instead of replacing previous output.
- [ ] Raw and parsed output can be loaded independently for a selected run.
- [ ] Run metadata records action, lifecycle group, status, timestamps, mode,
      model, and artifact provenance.
- [ ] Feature payloads do not embed all historical output.
- [ ] Existing retained lifecycle logs have a documented migration behavior.
- [ ] API and frontend tests cover multiple attempts of the same action.

## Status

Pending

## Notes

The first console-history slice derives runs from the separate lifecycle
objects already retained in feature state. Those objects still overwrite older
attempts of the same action.
