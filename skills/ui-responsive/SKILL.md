---
name: ui-responsive
description: "Responsive layout, breakpoint alignment, horizontal overflow, fluid typography, and WCAG 2.2 touch-target specialist. Detects fixed-width overflow hazards, mixed Bootstrap/Tailwind breakpoint scales, unwrapped tables, and undersized mobile interactive targets."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Responsive Layout & Breakpoint Specialist (`ui-responsive`)

Audit mobile-first responsiveness, overflow resilience, breakpoint alignment, fluid typography, and touch ergonomics across all target viewports (`375px`, `768px`, `1280px`, `1440px`).

## Workflow

1. **Run Deterministic Responsive & Token Scanner**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_tokens.py . --json
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_bootstrap.py . --json
   ```
2. **Audit Responsive Risks**:
   - **Horizontal Overflow Hazards**: Replace fixed `width: 600px+` with `max-width` + `width: 100%` (or `min(100%, ...)`), wrap wide `<table>` elements in `.table-responsive` or `overflow-x-auto`, check `100vw` scrollbar-width bugs, and constrain `img`/`svg`/`video` with `max-width: 100%`.
   - **Breakpoint Harmony**: Detect conflicting custom `@media` breakpoints (e.g. mixing Bootstrap `576/992/1200/1400` with Tailwind `640/1024/1280/1536`).
   - **Touch Targets & Mobile Ergonomics**: Ensure buttons, links, checkboxes, and icon actions meet WCAG 2.2 `24x24px` minimum (`44x44px` recommended on touch viewports) with adequate spacing.
   - **Fluid Type & Container Queries**: Recommend `clamp()` fluid typography, `dvh`/`svh` instead of brittle mobile `100vh`, and CSS Container Queries (`@container`) for reusable cards/sidebars.
3. **Deliverable**: Write `deliverables/responsive_analysis.md` with viewport-specific remediation guidance.
