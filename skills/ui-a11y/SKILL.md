---
name: ui-a11y
description: "WCAG 2.2 accessibility and color contrast specialist. Computes exact WCAG AA/AAA luminance contrast ratios for hex, rgb, hsl, CSS named, Tailwind, and Bootstrap color pairs, and audits alt text, empty icon controls, focus rings, landmarks, heading hierarchy, form labels, keyboard interactivity, and viewport zoom."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# WCAG 2.2 Accessibility & Color Contrast Specialist (`ui-a11y`)

Verify deterministic WCAG 2.2 AA/AAA color contrast and semantic/keyboard accessibility across HTML, JSX/TSX, Vue, Svelte, Astro, Blade, and CSS.

## Workflow

1. **Run Static WCAG 2.2 & Utility Contrast Scanner**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_a11y_contrast.py . --json
   ```
2. **Compute Exact Contrast Ratios for Suspicious Color Pairs**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_a11y_contrast.py --fg "text-slate-400" --bg "bg-white" --json
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_a11y_contrast.py --fg "#ffc107" --bg "#f8f9fa" --json
   ```
   - Normal text requires `>= 4.5:1` (AA) / `>= 7.0:1` (AAA).
   - Large text (`>= 18pt` or `>= 14pt` bold) and UI component boundaries require `>= 3.0:1` (AA).
3. **Audit Core WCAG 2.2 Criteria**:
   - **Perceivable**: `<img alt>`, color contrast in light AND dark modes, non-color error cues, pinch-to-zoom (`no user-scalable=no`), captions/muted autoplay.
   - **Operable**: Visible `:focus-visible` indicator, zero positive `tabindex`, keyboard-accessible custom controls (`Enter`/`Space`), skip-to-content link, `prefers-reduced-motion`, touch targets `>= 24x24px`.
   - **Understandable & Robust**: `<html lang>`, `<main>` landmark, sequential headings (`h1 -> h2 -> h3`), labeled form controls (`<label for>` / `aria-label`), accessible names on icon-only buttons/links.
4. **Deliverable**: Write `deliverables/a11y_analysis.md` with exact WCAG criteria references, computed contrast ratios, and accessible replacements.
