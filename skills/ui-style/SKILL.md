---
name: ui-style
description: "CSS, SCSS, and styling architecture specialist. Audits cascade specificity hotspots, !important override wars, unbalanced syntax, duplicate rules, CSS @import waterfalls, undefined custom properties, inline style sprawl, animation reduced-motion safety, and modern CSS (@layer, container queries, logical properties)."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# CSS & Styling Architecture Specialist (`ui-style`)

Audit pure CSS, SCSS/Sass, CSS Modules, and inline styles for maintainability, cascade stability, and modern CSS best practices.

## Workflow

1. **Run Deterministic CSS & Style Scanner**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_css.py . --json
   ```
2. **Inspect Hotspots & Architecture**:
   - **Cascade & Specificity**: Flag ID selectors, deep nesting (`>= 5` levels), and specificity spikes (`>= 40`). Recommend `@layer`, `:where()`, or flat BEM/utility patterns.
   - **Override Hygiene**: Eliminate `!important` wars by fixing selector order and cascade layers.
   - **Syntax & Performance**: Fix unbalanced braces, runtime CSS `@import` waterfalls, duplicate selectors/properties, and deprecated properties (`clip`, `word-wrap`, `page-break-*`).
   - **Custom Properties & Motion**: Fix undefined `var(--*)` references, magic `z-index: 99999`, fixed `< 12px` font sizes, and add `@media (prefers-reduced-motion: reduce)` whenever animations/transitions exist.
   - **Inline Style Sprawl**: Consolidate repeated `style="..."` blocks into reusable classes or tokens.
3. **Deliverable**: Write `deliverables/style_css_analysis.md` with exact `file:line` citations and clean CSS/SCSS remediation snippets.
