---
name: ui
description: "Comprehensive Style, UI, Tailwind CSS (v3 & v4), Bootstrap (3/4/5), WCAG 2.2 accessibility, responsive layout, and design-token testing suite for Google Antigravity. Orchestrates 13 sub-skills and 9 specialist sub-agents combining zero-dependency static analyzers with Chrome DevTools MCP live rendered DOM verification, 0-100 UI health scoring, SARIF v2.1.0, interactive HTML reports, and drift tracking. Triggers on: UI audit, CSS audit, Tailwind audit, Bootstrap audit, style test, contrast check, responsive test, design tokens, layout overflow, visual check. Use this hub when the UI/styling domain is clear and the sub-workflow is unspecified; otherwise invoke the specific ui-* skill."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Antigravity UI (`ui`): Orchestrator Hub

**Invocation:** `/ui $ARGUMENTS`, where the first token selects the workflow (`audit`, `scan`, `live`, `report`, `drift`, `init`, `fix`, `doctor`, or a specialist domain: `style`, `tailwind`, `bootstrap`, `a11y`, `responsive`, `tokens`, `components`).

**Runtime:** Execute all bundled deterministic Python tools via:
`"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run <script.py>`
(On native Windows without Git Bash, use `"%USERPROFILE%\.gemini\config\plugins\antigravity-ui\scripts\agy-ui.cmd" run <script.py>`.)
When working directly inside a local checkout of `Antigravity-ui` (before running `install.sh`), substitute `./scripts/agy-ui run <script.py>`. All bundled scripts use pure Python 3.11-3.14 standard library with zero external package installation required.

## Quick Command Reference

| Command | Purpose | Primary Output |
| :--- | :--- | :--- |
| `/ui audit` | Full end-to-end Style, UI, Tailwind & Bootstrap audit (`Detect -> Scan -> Specialists -> Live -> Report`) | `deliverables/UI_AUDIT_REPORT.md`, `ui-report.sarif`, `UI_AUDIT_REPORT.html`, `UI_AUDIT_REPORT.pdf` |
| `/ui scan` | Phase 1: Deterministic stack fingerprinting & all static UI/CSS/Tailwind/Bootstrap/a11y/token/component scanners | `deliverables/ui-findings.json`, `deliverables/ui_stack_profile.md` |
| `/ui live` | Phase 3: Live rendered DOM, multi-viewport (`375px`-`1440px`), overflow, contrast & dark-mode check (merged via `--merge-live`) | `deliverables/live_ui_verification.md`, `deliverables/live-findings.json` |
| `/ui report` | Phase 4: 0-100 UI Health Score, Executive Markdown, OASIS SARIF v2.1.0, interactive HTML & executive PDF report | `deliverables/UI_AUDIT_REPORT.md`, `ui-report.sarif`, `UI_AUDIT_REPORT.html`, `UI_AUDIT_REPORT.pdf` |
| `/ui drift baseline \| compare \| history` | SQLite UI quality posture baseline snapshots & PR regression gating | `.ui-drift/baselines.db` |
| `/ui init [--ci]` | Scaffold stack-tailored `ui.yaml` and optional GitHub Actions SARIF/CI quality gate workflow (`init_ui.py`) | `ui.yaml`, `.github/workflows/antigravity-ui.yml` |
| `/ui fix` | Generate previewable unified diff (`emit_patch.py`) for safe mechanical CSS/Tailwind/Bootstrap renames | `deliverables/ui-autofix.diff` |
| `/ui doctor` | Verify Python 3.11-3.14 runtime, manifests, hooks, launchers, skills, and sub-agents | Terminal / JSON diagnostics |
| `/ui style` | CSS/SCSS architecture, specificity, `!important`, custom properties, `@layer`, reduced motion | `deliverables/style_css_analysis.md` |
| `/ui tailwind` | Tailwind CSS v3/v4 class conflicts, JIT purge hazards, v4 migration, `@theme` & Bootstrap collisions | `deliverables/tailwind_analysis.md` |
| `/ui bootstrap` | Bootstrap 3/4/5 12-column grid integrity, BS4->BS5 migration, `data-bs-*`, ARIA & SCSS order | `deliverables/bootstrap_analysis.md` |
| `/ui a11y` | Exact WCAG 2.2 + APCA `Lc` contrast math (incl. `oklch`/`rgba`), focus rings, landmarks & semantic HTML | `deliverables/a11y_analysis.md` |
| `/ui responsive` | Multi-viewport breakpoints, horizontal overflow risks, fluid typography & touch target sizing | `deliverables/responsive_analysis.md` |
| `/ui tokens` | Design-system token coverage, hardcoded color drift, dark-mode parity diffing & z-index scale | `deliverables/tokens_analysis.md` |
| `/ui components` | Interactive states, `<button type>` in forms, flex `truncate` + `min-w-0`, `100vh` traps & table wrappers | `deliverables/components_analysis.md` |

## Full Assessment Orchestration (`/ui audit`)

When the user invokes `/ui audit` (or asks for a comprehensive Style/UI/Tailwind/Bootstrap test of the workspace or a live URL), execute this staged pipeline using Google Antigravity's `run_workflow` (`phase(...)` + `parallel(...)` + `agent(..., type_name="ui-*")`) or `invoke_subagent`:

1. **Stack Discovery & Deterministic Static Scan (`Phase 1`)**:
   - Run `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json`
   - Run `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py --scan . --findings-out deliverables/ui-findings.json --json`
   - Delegate to `ui-recon` to summarize stack findings (frontend frameworks, Tailwind v3/v4, Bootstrap 3/4/5, coexistence collision risks, design tokens) in `deliverables/ui_stack_profile.md`.
2. **Parallel Specialist Fan-Out (`Phase 2`)**:
   - Fan out in parallel across `recommended_specialists` from `detect_ui_stack.py` (`ui-style`, `ui-tailwind`, `ui-bootstrap`, `ui-a11y`, `ui-responsive`, `ui-tokens`, `ui-components`).
   - Each specialist reads `deliverables/ui-findings.json`, runs its dedicated deterministic script, inspects high-impact templates/stylesheets directly, and writes its focused deliverable with concrete code fixes.
3. **Hybrid Live Rendered DOM & Viewport Verification (`Phase 3`, when URL or dev server available)**:
   - Follow `references/live-browser-verification.md` and delegate to `ui-live-verifier` (or run `ui-live`) using `chrome-devtools-mcp` / `browser` subagent to verify computed contrast, horizontal overflow (`scrollWidth > clientWidth`), clipped text, broken images/fonts, responsive grids across `375px`, `768px`, `1280px`, and `1440px`, and light/dark theme parity, saving structured snapshots to `deliverables/live-findings.json`.
4. **Deterministic Scoring, Patch Preview & Executive Reporting (`Phase 4`)**:
   - Generate scored SARIF v2.1.0, standalone HTML dashboard, and reviewed A4 PDF report (pass `--merge-live deliverables/live-findings.json` when Phase 3 ran, and optional `--drift-json`):
     `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py --input deliverables/ui-findings.json --sarif-out deliverables/ui-report.sarif --html-out deliverables/UI_AUDIT_REPORT.html --pdf-out deliverables/UI_AUDIT_REPORT.pdf --json`
   - Confirm `pdf_review.status == "PASS"` before presenting the PDF report.
   - Optionally preview deterministic mechanical fixes via `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run emit_patch.py . --out deliverables/ui-autofix.diff`.
   - Write `deliverables/UI_AUDIT_REPORT.md` using the 0-100 UI Health Score rubric (`references/ui-scoring-rubric.md`) and prioritized remediation patches (`references/framework-migration-guide.md`).

## Sub-Skills

1. **ui-scan**: Phase 1 deterministic stack fingerprinting & full static codebase scan
2. **ui-audit**: Phase 2 parallel multi-agent UI, CSS, Tailwind & Bootstrap audit
3. **ui-live**: Phase 3 live Chrome DevTools / browser multi-viewport & DOM verification
4. **ui-report**: Phase 4 0-100 UI Health Score, Markdown, SARIF v2.1.0 & HTML reporting
5. **ui-drift**: SQLite UI quality posture baseline snapshots & PR regression gating
6. **ui-style**: CSS/SCSS architecture, specificity, `!important`, custom properties & motion
7. **ui-tailwind**: Tailwind CSS v3/v4 conflicts, JIT purge hazards, migration & coexistence
8. **ui-bootstrap**: Bootstrap 3/4/5 grid integrity, BS5 migration, components, ARIA & SCSS order
9. **ui-a11y**: WCAG 2.2 AA/AAA + APCA contrast calculator, focus rings, landmarks & semantic HTML
10. **ui-responsive**: Breakpoint harmony, overflow detection, fluid typography & touch targets
11. **ui-tokens**: Design tokens, hardcoded color drift, dark-mode parity & z-index scale
12. **ui-components**: Component interactive states, form ergonomics, flex truncation & viewport traps

## Subagents

- `ui-recon`
- `ui-style`
- `ui-tailwind`
- `ui-bootstrap`
- `ui-a11y`
- `ui-responsive`
- `ui-tokens`
- `ui-components`
- `ui-live-verifier`

## Reference Files

Load on demand (do NOT read all upfront):
- `references/ui-scoring-rubric.md`: 0-100 UI Health Score pillar weights, per-rule caps, CI gates, and letter grades
- `references/framework-migration-guide.md`: Tailwind v3->v4, Bootstrap 4->5, and Bootstrap+Tailwind coexistence patterns
- `references/live-browser-verification.md`: Chrome DevTools MCP & browser subagent inspection scripts and `--merge-live` JSON bridge
