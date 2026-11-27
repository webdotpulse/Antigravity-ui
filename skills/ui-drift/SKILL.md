---
name: ui-drift
description: "SQLite UI quality posture baseline and regression drift monitor. Snapshots ui-findings.json or SARIF into .ui-drift/baselines.db and compares subsequent audits to catch new, regressed, fixed, and unchanged Style, Tailwind, Bootstrap, and a11y issues."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# UI Posture Drift & Regression Monitor (`ui-drift`)

Track Style, UI, Tailwind, Bootstrap, and WCAG accessibility health over time and gate regressions in CI or before release.

## Commands

- **Capture a Baseline Snapshot**:
  ```bash
  "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run ui_drift.py baseline --label main --scan . --json
  ```
  (Or pass `--input deliverables/ui-findings.json` / `--input deliverables/ui-report.sarif`.)

- **Compare Current State Against Baseline**:
  ```bash
  "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run ui_drift.py compare --baseline main --scan . --fail-on-regression --json
  ```

- **Inspect Snapshot History**:
  ```bash
  "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run ui_drift.py history --limit 20 --json
  ```

## Reporting Guidance

- Present the score delta (`baseline -> current`), counts of `new`, `regressed`, `fixed`, and `unchanged` findings, and highlight every newly introduced `critical` or `high` UI/a11y defect with exact `file:line` references.
