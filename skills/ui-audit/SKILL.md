---
name: ui-audit
description: "Phase 2 full parallel multi-agent Style, UI, Tailwind CSS, Bootstrap, accessibility, responsive layout, and design-token audit. Orchestrates ui-* specialist sub-agents via run_workflow or invoke_subagent after static stack detection."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Phase 2: Parallel Multi-Agent UI Audit (`ui-audit`)

Orchestrate specialist sub-agents across every styling, layout, framework, and accessibility pillar detected in the target repository.

## Workflow

1. **Run Phase 1 Prerequisites** (if `deliverables/ui-findings.json` does not exist yet):
   - `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json`
   - `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py --scan . --findings-out deliverables/ui-findings.json --json`
2. **Fan Out Across Recommended Specialists in Parallel**:
   Use Google Antigravity's `run_workflow` (`phase(...)` + `parallel(...)` + `agent(..., type_name="ui-*")`) or parallel `invoke_subagent` calls across the `recommended_specialists` list returned by `detect_ui_stack.py`:
   - `ui-style` — CSS/SCSS cascade, specificity, `!important`, custom properties, animations
   - `ui-tailwind` (when Tailwind detected) — utility conflicts, JIT purge hazards, v3->v4 migration, coexistence
   - `ui-bootstrap` (when Bootstrap detected) — 12-column grid, BS4->BS5 migration, `data-bs-*`, component ARIA, SCSS order
   - `ui-a11y` — WCAG 2.2 AA/AAA contrast, focus indicators, landmarks, semantic HTML, forms
   - `ui-responsive` — breakpoint alignment, horizontal overflow risks, fluid typography, touch targets
   - `ui-tokens` — design tokens, hardcoded color drift, dark-mode parity, z-index scales
   - `ui-components` — interactive states (hover/focus/disabled/loading/empty/error) and UI ergonomics
3. **Optional Live Browser Verification (`Phase 3`)**:
   - If the user supplied a URL or has a running local dev server, follow `ui-live` via `ui-live-verifier` to verify computed styles, responsive viewports, and visual alignment.
4. **Consolidate & Report (`Phase 4`)**:
   - Run `ui-report` to generate `deliverables/UI_AUDIT_REPORT.md`, `deliverables/ui-report.sarif`, `deliverables/UI_AUDIT_REPORT.html`, and `deliverables/UI_AUDIT_REPORT.pdf` (verifying automated PDF review `"status": "PASS"`).
