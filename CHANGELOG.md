# Changelog

## [1.0.0] - 2026-11-27

### Added
- Native Google Antigravity plugin bundle (`antigravity-ui`) with 13 sub-skills (1 orchestrator + 5 lifecycle + 7 specialist) and 9 least-privilege specialist sub-agents.
- 14 zero-dependency Python 3.11-3.14 stdlib scripts (`runtime.py`, `detect_ui_stack.py`, `audit_css.py`, `audit_tailwind.py`, `audit_bootstrap.py`, `audit_a11y_contrast.py`, `audit_tokens.py`, `audit_components.py`, `emit_patch.py`, `init_ui.py`, `generate_ui_report.py`, `ui_pdf_report.py`, `ui_drift.py`, `portability_check.py`) plus cross-platform `scripts/agy-ui` and `scripts/agy-ui.cmd` launchers.
- Exact WCAG 2.2 + APCA `Lc` color contrast engine supporting `#hex`/`#rrggbbaa`, `rgba()`/`hsla()` alpha compositing, CSS Color 4 `oklch()`/`oklab()`, complete Tailwind v3/v4 palettes (including slash opacity and `dark:` variant pairs), and Bootstrap 5 tokens.
- Monorepo-aware stack detection, `ui.yaml` framework/scope/threshold/ignore-rule wiring, inline `agy-ui-disable-next-line` suppressions, JSX expression masking, dark-mode token parity diffing, component ergonomics checks, dry-run/apply unified-diff autofix patching (`emit_patch.py`), and stack-tailored `ui.yaml` + GitHub Actions CI scaffolding (`init_ui.py`).
- Hybrid live rendered DOM & multi-viewport verification guide (`ui-live`, `ui-live-verifier`) leveraging Chrome DevTools MCP (`chrome-devtools-mcp`) and the `browser` subagent, with `--merge-live` integration into unified scoring, SARIF, HTML, PDF, and drift baselines.
- Deterministic 0-100 UI Health Score across 6 pillars (`a11y`, `style`, `tailwind`, `bootstrap`, `responsive`, `tokens`) with per-rule saturation caps, `--fail-on-gate` CI enforcement, OASIS SARIF v2.1.0 export, searchable interactive dark/light HTML dashboard, reviewed executive A4 PDF reports (3-tier `chromium`/`weasyprint`/`stdlib` renderer with automated `"status": "PASS"` review), and multiset SQLite posture drift tracking.
- Two `PreToolUse` hooks (`guard-ui-command.py`, `validate-ui-deliverable.py`) fronted by a fast-skip Node dispatcher (`run-python-hook.js`).
- Cross-platform `install.sh`, `install.ps1`, `uninstall.sh`, `uninstall.ps1`, CI workflow, documentation, and full pytest verification suite (51 tests).
