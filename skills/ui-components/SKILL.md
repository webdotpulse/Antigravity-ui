---
name: ui-components
description: "UI component states, form ergonomics, feedback patterns, and visual hierarchy specialist. Reviews buttons, inputs, tables, modals, drawers, alerts, and navigation for complete interactive state coverage (default, hover, focus-visible, active, disabled, loading, empty, error) across CSS, Tailwind, and Bootstrap."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# UI Component Ergonomics & Interactive States Specialist (`ui-components`)

Audit real-world component polish beyond syntax: combine deterministic static checks (`audit_components.py`) with interactive surface reviews so every control communicates clear state, feedback, hierarchy, and resilience to edge-case content.

## Workflow

1. **Run Deterministic Component Ergonomics Scanner**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_components.py . --json
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json
   ```
   Read `deliverables/ui-findings.json` if already generated during `/ui scan`.
2. **Inspect Key UI Components Directly**:
   - **Form & Button Safety**: Fix `<button>` inside `<form>` missing explicit `type="button"|"submit"`, replace placeholder-only inputs with persistent visible `<label>` elements, and verify inline error messages wired with `aria-describedby` + `aria-invalid`.
   - **Edge-Case Content & Viewport Resilience**: Fix flex children with `truncate` / `text-truncate` missing `min-w-0`, replace brittle static `100vh` / `h-screen` with `100dvh` / `h-dvh`, wrap non-Bootstrap `<table>` elements in `overflow-x-auto`, and verify empty/loading states.
   - **Interactive State Matrix**: Check buttons, links, cards, tabs, and inputs for complete state styling: `default`, `:hover`, `:focus-visible`, `:active`, `:disabled` (`disabled:` / `.disabled`), and `aria-busy` / loading states.
   - **Overlays & Layering**: Verify modals, dropdowns, tooltips, and sticky headers use a coherent z-index stack, backdrop contrast, focus trapping, and Escape-key dismissal.
3. **Deliverable**: Write `deliverables/components_analysis.md` with concrete component-level fixes and code diffs.
