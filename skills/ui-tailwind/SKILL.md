---
name: ui-tailwind
description: "Tailwind CSS v3 and v4 specialist. Audits conflicting utility classes in the same variant scope, duplicate classes, dynamic string interpolation JIT purge hazards, v3-to-v4 deprecated utilities and @tailwind directives, @apply bloat, arbitrary value sprawl, config content globs, and Tailwind+Bootstrap collisions."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Tailwind CSS v3 & v4 Specialist (`ui-tailwind`)

Audit Tailwind CSS configuration, utility hygiene, JIT purge safety, v4 CSS-first migration readiness, and framework coexistence.

## Workflow

1. **Run Stack & Tailwind Static Analyzers**:
   ```bash
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json
   "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_tailwind.py . --json
   ```
2. **Deep-Dive Audit Checklist**:
   - **Class Conflicts & Duplicates**: Eliminate contradictory utilities in the same variant scope (e.g., `p-4 p-6`, `flex block`, `text-sm text-lg`, `bg-red-500 bg-blue-500`) and verify dynamic overrides use `tailwind-merge` (`twMerge`).
   - **JIT Purge Safety**: Replace dynamically interpolated class names (`` `bg-${tone}-500` `` or `'text-' + size`) with complete literal class lookup maps.
   - **Tailwind v3 -> v4 Migration**: Upgrade `@tailwind base/components/utilities;` to `@import "tailwindcss";`, replace `bg-opacity-*`/`text-opacity-*` with slash opacity (`bg-black/50`), update `flex-grow`/`flex-shrink`/`overflow-ellipsis`, migrate `tailwind.config.*` theme tokens to `@theme { ... }` (or add `@config`), and guard `outline-none` with `focus-visible:ring-*` / `outline-hidden`.
   - **Design System Discipline**: Reduce arbitrary value sprawl (`w-[347px]`, `text-[#1a2b3c]`), `!` important modifiers, and mega `@apply` chains.
   - **Bootstrap Coexistence**: If Bootstrap is also present, enforce `prefix(tw)` (v4) / `prefix: 'tw-'` + `preflight: false` (v3) and resolve `.container`/`.collapse`/`.shadow` collisions.
3. **Deliverable**: Write `deliverables/tailwind_analysis.md` with exact `file:line` fixes and migration diffs.
