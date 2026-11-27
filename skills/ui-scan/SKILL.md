---
name: ui-scan
description: "Phase 1 deterministic frontend stack detection and static Style, UI, Tailwind CSS, Bootstrap, WCAG 2.2 accessibility, and design-token scanning. Runs detect_ui_stack.py and generate_ui_report.py --scan to produce deliverables/ui-findings.json and deliverables/ui_stack_profile.md."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Phase 1: Deterministic UI & Style Scan (`ui-scan`)

Run a fast, zero-dependency static inventory of the repository's styling stack and UI defect surface before launching specialist deep dives.

## Execution Steps

1. **Fingerprint Frontend & CSS Frameworks**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json
   ```
   (Use `./scripts/agy-ui` inside a local checkout of `Antigravity-ui`.)
2. **Run Aggregated Static UI Scanners**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py --scan . --findings-out deliverables/ui-findings.json --json
   ```
3. **Write Stack & Scan Profile (`deliverables/ui_stack_profile.md`)**:
   - Record detected frontend frameworks, CSS/SCSS engines, Tailwind version (v3 vs v4), Bootstrap version (3/4/5), UI component libraries, design token count, dark-mode support, coexistence collision risk, and initial 0-100 UI Health Score.
   - List `recommended_specialists` to guide Phase 2 (`/ui audit`).
   - Group top `critical` and `high` static findings by file for immediate triage.
