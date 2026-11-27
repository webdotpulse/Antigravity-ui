# Antigravity UI Health Scoring Rubric

Antigravity UI computes a deterministic **0-100 UI Health Score** via `generate_ui_report.py` so results are reproducible across local runs and CI pipelines.

## Pillar Weights

| Pillar | Weight (All Active) | Scope |
| :--- | :---: | :--- |
| `a11y` | 25% | WCAG 2.2 AA/AAA + APCA `Lc` contrast, focus indicators, landmarks, alt text, form labels, viewport zoom |
| `style` | 20% | CSS/SCSS syntax, specificity, `!important`, nesting depth, `@import` waterfalls, inline style sprawl, form button types |
| `tailwind` | 15% | Conflicting utilities, dynamic JIT purge hazards, v3->v4 deprecations & trailing `!`, `@apply` & arbitrary value hygiene |
| `bootstrap` | 15% | 12-column grid validity, BS4->BS5 migration, `data-bs-*` attributes, component ARIA & SCSS order |
| `responsive` | 15% | Fixed-width overflow risks, breakpoint harmony, `.table-responsive` / unwrapped tables, `100vh` traps, flex truncation, touch targets |
| `tokens` | 10% | Declared CSS/SCSS tokens, hardcoded color drift, undefined `var(--*)` references, dark-mode token & Tailwind `dark:` parity |

When a framework (`tailwind` or `bootstrap`) is not detected in the repository, its weight is redistributed proportionally across the remaining active pillars so non-Tailwind or non-Bootstrap projects are scored fairly out of 100. Live browser verification findings merged via `--merge-live` feed into these same pillars.

## Severity Penalties & Per-Rule Saturation Caps

Each finding deducts from its pillar score, capped per `rule_id` within a pillar so a single noisy rule in a large repository cannot immediately clamp a pillar to `0.0` and hide incremental cleanup progress:

| Severity | Step Penalty | Per-Rule Cap | Typical Examples |
| :--- | :---: | :---: | :--- |
| `critical` | -18.0 | -36.0 | Unbalanced CSS braces breaking stylesheet parsing; viewport zoom lock (`user-scalable=no`) |
| `high` | -8.0 | -24.0 | Tailwind utility conflicts; dynamic JIT purge bugs; Bootstrap non-column `.row` child; BS4 `data-toggle` in BS5; unlabeled icon buttons; removed focus outlines; Tailwind+Bootstrap collisions; live horizontal overflow; contrast < 3:1 |
| `medium` | -3.5 | -14.0 | High specificity / ID selectors; `!important` overuse; BS grid sum > 12; BS4 renamed utilities; missing `.table-responsive`; fixed large widths; hardcoded color drift; dark-mode missing token override; missing `<button type>` in `<form>`; flex `truncate` without `min-w-0`; contrast 3:1-4.5:1; tiny touch targets |
| `low` | -1.0 | -6.0 | Duplicate CSS selectors/properties; duplicate Tailwind utilities; deprecated CSS properties; `100vh` mobile trap; missing Tailwind `dark:` pairs; bloated `@apply` |
| `info` | 0.0 | 0.0 | Advisory hints (e.g. Tailwind v4 scale shifts) |

## CI Quality Gates (`--fail-on-gate`)

`generate_ui_report.py --fail-on-gate` enforces `ui.yaml` thresholds and exits `1` if any gate fails:
- `thresholds.min_health_score` (default: `80`)
- `thresholds.fail_on.<severity>` (default: `critical: 1`, `high: 5`)

## Grade Scale

| Score | Grade | Release Guidance |
| :---: | :---: | :--- |
| 95-100 | `A+` | Production-ready UI craft |
| 90-94.9 | `A` | Strong UI quality, minor polish opportunities |
| 85-89.9 | `A-` | Healthy codebase, address medium findings in normal sprint work |
| 80-84.9 | `B+` | Passes default CI quality gate (`min_health_score: 80`) |
| 70-79.9 | `B` / `B-` | Noticeable styling/framework debt; prioritize high-severity fixes |
| 60-69.9 | `C` | Significant UI, layout, or accessibility defects |
| < 60 | `D` / `F` | Failing UI gate; fix critical/high issues before release |
