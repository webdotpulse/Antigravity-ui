# Antigravity UI User Guide

## Getting Started

1. Install the plugin with `bash install.sh` (Linux/macOS) or `install.ps1` (Windows).
2. Open any frontend project (React, Next.js, Vue, Nuxt, Svelte, Astro, Angular, Laravel Blade, Django/Jinja, Rails, or static HTML—including monorepos) in Google Antigravity.
3. Optional: run `/ui init` (or `agy-ui run init_ui.py . --ci`) to scaffold a stack-tailored `ui.yaml` and GitHub Actions SARIF workflow, or copy `ui.yaml.example` to `ui.yaml`.
4. Run `/ui audit` for a full assessment, or targeted checks such as `/ui tailwind`, `/ui bootstrap`, `/ui a11y`, `/ui components`, `/ui live http://localhost:5173`, or `/ui fix`.

## Suppressing Intentional Exceptions

- **Global rule suppressions (`ui.yaml`)**: Add rule IDs to `ignore_rules: [css-id-selector, tw-v4-scale-rename]`.
- **Inline line suppressions**: Add a comment in CSS/SCSS (`/* agy-ui-disable-next-line css-id-selector */` or `// agy-ui-disable-next-line ...`) or HTML/JSX (`<!-- agy-ui-disable-next-line a11y-img-missing-alt -->`). Omit rule IDs to suppress all rules on that line.

## CI Quality & Regression Gating

Enforce `ui.yaml` score & severity thresholds directly in CI:

```bash
"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py \
  --scan . \
  --sarif-out deliverables/ui-report.sarif \
  --html-out deliverables/UI_AUDIT_REPORT.html \
  --pdf-out deliverables/UI_AUDIT_REPORT.pdf \
  --fail-on-gate
```

Save a baseline on `main`:

```bash
"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run ui_drift.py baseline --label main --scan .
```

Compare pull requests against the baseline and fail on regressions:

```bash
"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run ui_drift.py compare --baseline main --scan . --fail-on-regression
```
