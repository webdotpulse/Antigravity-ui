---
name: ui-bootstrap
description: "Bootstrap 3, 4, and 5 specialist. Audits 12-column grid hierarchy (.container > .row > .col-*), column span overflows (>12), Bootstrap 4-to-5 renamed/removed utility classes and data-bs-* attributes, component semantics and ARIA (.btn, .btn-close, .modal, .navbar-toggler, .table-responsive), and SCSS import order."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Bootstrap 3 / 4 / 5 Specialist (`ui-bootstrap`)

Audit Bootstrap grid integrity, component markup, BS4->BS5 migration completeness, accessibility attributes, and SCSS theming architecture.

## Workflow

1. **Run Stack & Bootstrap Static Analyzers**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_bootstrap.py . --json
   ```
2. **Deep-Dive Audit Checklist**:
   - **12-Column Grid Structure**: Verify `.row` sits inside `.container` / `.container-fluid` / `.container-{bp}` (preventing negative-margin horizontal scrollbars), direct children of `.row` are `.col` / `.col-*` (or `.row` declares `.row-cols-*`), per-breakpoint column sums do not silently exceed 12, and `.col-*` elements are never orphaned outside `.row`.
   - **Bootstrap 4 -> 5 Migration**: Replace `ml-*`/`mr-*`/`pl-*`/`pr-*` with `ms-*`/`me-*`/`ps-*`/`pe-*`, `text-left`/`text-right` with `text-start`/`text-end`, `badge-primary` with `text-bg-primary`, `form-group`/`custom-select`/`btn-block`/`no-gutters`/`sr-only`/`jumbotron`/`card-deck`, and upgrade all `data-toggle`/`data-target`/`data-dismiss` attributes to `data-bs-*`.
   - **Component Semantics & ARIA**: Replace `<div class="btn">` with native `<button>`/`<a>`, require `aria-label="Close"` on `.btn-close`, verify `.modal` has `tabindex="-1"` and `aria-labelledby`, ensure `.navbar-toggler` exposes `aria-controls`/`aria-expanded`/`aria-label`, wrap `.table` in `.table-responsive`, and verify `.alert-dismissible` includes `.btn-close`.
   - **SCSS Theming & CSS Variables**: Enforce `functions` -> overrides -> `variables` -> `maps` -> `mixins` import order and prefer `--bs-*` CSS custom properties over `!important` overrides.
3. **Deliverable**: Write `deliverables/bootstrap_analysis.md` with exact `file:line` fixes and upgraded markup examples.
