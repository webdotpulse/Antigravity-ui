# Antigravity UI Command & Script Reference

## Slash Commands (Google Antigravity)

| Command | Skill Invoked | Description |
| :--- | :--- | :--- |
| `/ui audit` | `ui` / `ui-audit` | Full end-to-end static + parallel specialist + optional live UI audit |
| `/ui scan` | `ui-scan` | Phase 1 stack detection + deterministic static codebase scan |
| `/ui live` | `ui-live` | Phase 3 live rendered DOM, multi-viewport & computed-style verification (`--merge-live`) |
| `/ui report` | `ui-report` | Phase 4 0-100 UI Health Score, Markdown, SARIF v2.1.0 & interactive HTML dashboard |
| `/ui drift` | `ui-drift` | Multiset SQLite baseline snapshots (`baseline`, `compare`, `history`) |
| `/ui init` | `ui` | Scaffold stack-tailored `ui.yaml` and optional GitHub Actions SARIF workflow (`init_ui.py`) |
| `/ui fix` | `ui` | Preview or apply safe mechanical CSS/Tailwind/Bootstrap migration diffs (`emit_patch.py`) |
| `/ui style` | `ui-style` | CSS/SCSS architecture, cascade, specificity & animation audit |
| `/ui tailwind` | `ui-tailwind` | Tailwind CSS v3/v4 conflicts, JIT purge bugs, migration & coexistence |
| `/ui bootstrap` | `ui-bootstrap` | Bootstrap 3/4/5 12-column grid, BS5 migration, ARIA & SCSS order |
| `/ui a11y` | `ui-a11y` | WCAG 2.2 + APCA color contrast calculator & static accessibility audit |
| `/ui responsive` | `ui-responsive` | Breakpoints, mobile overflow risks, fluid typography & touch targets |
| `/ui tokens` | `ui-tokens` | Design tokens, hardcoded color drift, dark-mode parity & z-index scale |
| `/ui components` | `ui-components` | Component ergonomics, form safety, flex truncation, `100vh` traps & visual hierarchy |

## Managed CLI Scripts (`agy-ui` / `agy-ui.cmd`)

Invoke from anywhere using `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui"` (or `scripts\agy-ui.cmd` on Windows, or `./scripts/agy-ui` inside this repo):

```bash
# Runtime & bundle health
agy-ui doctor --json
agy-ui version

# Stack & framework detection (monorepo-aware + ui.yaml overrides)
agy-ui run detect_ui_stack.py . --json

# Dedicated analyzers
agy-ui run audit_css.py . --json
agy-ui run audit_tailwind.py . --json
agy-ui run audit_bootstrap.py . --json
agy-ui run audit_a11y_contrast.py . --json
agy-ui run audit_a11y_contrast.py --fg "oklch(0.65 0.03 255)" --bg "bg-white" --json
agy-ui run audit_tokens.py . --json
agy-ui run audit_components.py . --json

# Aggregated scoring, live DOM merging, CI gating, SARIF v2.1.0, HTML & executive PDF report
agy-ui run generate_ui_report.py --scan . \
  --merge-live deliverables/live-findings.json \
  --drift-json deliverables/ui-drift.json \
  --findings-out deliverables/ui-findings.json \
  --sarif-out deliverables/ui-report.sarif \
  --html-out deliverables/UI_AUDIT_REPORT.html \
  --pdf-out deliverables/UI_AUDIT_REPORT.pdf \
  --fail-on-gate --json

# Standalone executive A4 PDF generator & automated quality review (auto: chromium -> weasyprint -> stdlib)
agy-ui run ui_pdf_report.py --input deliverables/ui-findings.json --pdf-out deliverables/UI_AUDIT_REPORT.pdf --json

# Safe mechanical patch preview (dry-run by default; pass --apply to write)
agy-ui run emit_patch.py . --out deliverables/ui-autofix.diff

# Scaffold stack-tailored ui.yaml + GitHub Actions SARIF quality gate
agy-ui run init_ui.py . --ci

# SQLite posture drift
agy-ui run ui_drift.py baseline --label main --scan . --json
agy-ui run ui_drift.py compare --baseline main --scan . --drift-out deliverables/ui-drift.json --fail-on-regression --json
agy-ui run ui_drift.py history --json

# Plugin frontmatter, hooks, rule-budget & launcher linter
agy-ui run portability_check.py --strict
```
