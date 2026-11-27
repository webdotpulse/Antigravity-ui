---
name: ui-tokens
description: "Design system tokens, theme consistency, and dark-mode parity specialist. Extracts CSS custom properties, Tailwind @theme tokens, and Bootstrap/SCSS variables to flag hardcoded color drift, undefined variables, inconsistent spacing/radii/z-index scales, and missing dark-theme token overrides."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Design System Tokens & Theming Specialist (`ui-tokens`)

Audit visual consistency, token adoption, dark-mode parity, and styling scalability across stylesheets and component templates.

## Workflow

1. **Run Token & CSS Variable Analyzers**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_tokens.py . --json
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_css.py . --json
   ```
2. **Audit Design Token Hygiene**:
   - **Color Token Drift**: Replace hardcoded hex/rgb values that duplicate or nearly match declared `--*` / `$*` / `@theme` tokens with semantic token references.
   - **Undefined Custom Properties**: Resolve every `var(--*)` reference lacking a declaration or fallback.
   - **Dark-Mode Parity**: Verify surface, text, border, muted, and semantic status tokens (`success`, `warning`, `danger`, `info`) have paired overrides in `[data-theme="dark"]`, `[data-bs-theme="dark"]`, `.dark`, or `@media (prefers-color-scheme: dark)`.
   - **Scale Governance**: Consolidate ad-hoc radii, shadows, font sizes, and magic `z-index` values (`9999+`) into bounded semantic scales.
3. **Deliverable**: Write `deliverables/tokens_analysis.md` with a token inventory, drift map, and proposed semantic token sheet.
