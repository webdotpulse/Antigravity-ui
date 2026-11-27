---
name: ui-report
description: "Phase 4 deterministic 0-100 UI Health Score, Executive Markdown report, OASIS SARIF v2.1.0 export, interactive HTML dashboard, and executive A4 PDF report generator. Produces deliverables/UI_AUDIT_REPORT.md, deliverables/ui-report.sarif, deliverables/UI_AUDIT_REPORT.html, and deliverables/UI_AUDIT_REPORT.pdf."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Phase 4: Executive UI Report, SARIF, HTML & PDF Dashboard (`ui-report`)

Produce reproducible, CI-ready UI quality artifacts (Markdown, OASIS SARIF v2.1.0, interactive HTML dashboard, and executive A4 PDF report) from static scans, specialist analyses, and optional live browser findings.

## Workflow

1. **Generate Scored SARIF v2.1.0, Interactive HTML & Executive PDF Report**:
   - From an existing `deliverables/ui-findings.json` (optionally merging Phase 3 browser snapshots via `--merge-live` and drift deltas via `--drift-json`):
     ```bash
     "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py \
       --input deliverables/ui-findings.json \
       --sarif-out deliverables/ui-report.sarif \
       --html-out deliverables/UI_AUDIT_REPORT.html \
       --pdf-out deliverables/UI_AUDIT_REPORT.pdf \
       --json
     ```
   - Or scan, enforce `ui.yaml` CI gates (`--fail-on-gate`), and generate all deliverables in one step:
     ```bash
     "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py \
       --scan . \
       --findings-out deliverables/ui-findings.json \
       --sarif-out deliverables/ui-report.sarif \
       --html-out deliverables/UI_AUDIT_REPORT.html \
       --pdf-out deliverables/UI_AUDIT_REPORT.pdf \
       --fail-on-gate \
       --json
     ```
   - Or generate/regenerate only the PDF report directly with `ui_pdf_report.py` (`--engine auto|chromium|weasyprint|stdlib`):
     ```bash
     "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run ui_pdf_report.py \
       --input deliverables/ui-findings.json \
       --pdf-out deliverables/UI_AUDIT_REPORT.pdf \
       --json
     ```
   - Verify automated PDF review passes (`pdf_review.status == "PASS"`) before presenting the PDF to the user.
2. **Write Executive Markdown Summary (`deliverables/UI_AUDIT_REPORT.md`)**:
   - Include the overall 0-100 UI Health Score, letter grade, per-pillar breakdown table (`style`, `tailwind`, `bootstrap`, `a11y`, `responsive`, `tokens`), stack summary, and live verification summary (if executed).
   - Prioritize remediation into **P0 Critical/Blocking**, **P1 High Impact**, **P2 Medium Polish**, and **P3 Low Hygiene** with exact `file:line` citations and copy-pasteable CSS/Tailwind/Bootstrap diffs.
3. **Optional Drift Baseline Offer**:
   - Recommend running `/ui drift baseline` so future PRs can gate UI quality regressions automatically.
