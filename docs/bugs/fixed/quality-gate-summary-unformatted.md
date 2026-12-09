# Bug: RFE quality gate shows submit.py's table as one run-on paragraph

## Summary

`run_rfe_quality_gate` returned only `submit.py --auto-approve` output as the
gate summary, and the Quality gate card rendered it in a `<p>`. The
fixed-width submission table collapsed into one unreadable line, and the
auto-fix agent's own Markdown report (score, feasibility, open questions)
appeared only in the raw log pane.

## Fix

The runner keeps the auto-fix run's final `result` text as `report` and the
helper output as `submission_output`. The card renders the report with
`MarkdownContent` and the submission output as preformatted text in a
collapsible "Jira submission output" section (open when there is no report).

## Verification

Image build (`vite build`) passed; feature-3's gate report was backfilled from
its saved auto-fix run, and the Quality gate tab renders it formatted
(Breadboard CC-186, 2026-12-09).
