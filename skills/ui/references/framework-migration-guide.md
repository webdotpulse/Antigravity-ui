# Tailwind CSS & Bootstrap Migration and Coexistence Patterns

## 1. Tailwind CSS v3 -> v4 Upgrades

| Legacy v3 Pattern | Modern v4 Replacement | Why |
| :--- | :--- | :--- |
| `@tailwind base; @tailwind components; @tailwind utilities;` | `@import "tailwindcss";` | Unified CSS-first entry point |
| `tailwind.config.js` `theme.extend` | `@theme { --color-brand: #0284c7; }` | Native CSS custom properties exposed to both utilities and custom CSS |
| `bg-black bg-opacity-50` | `bg-black/50` | `*-opacity-*` utilities removed in v4 |
| `flex-grow` / `flex-shrink` | `grow` / `shrink` | Canonical shorter utility names |
| `overflow-ellipsis` | `text-ellipsis` | Standardized naming |
| `outline-none` | `outline-hidden` (with `focus-visible:ring-2`) | Preserves forced-colors mode accessibility |
| `!p-4` | `p-4!` | Trailing important modifier in v4 |
| `` `bg-${color}-500` `` | Static lookup map `{ red: "bg-red-500" }` | Prevents JIT class purging in production |

## 2. Bootstrap 4 -> 5 Upgrades

| Legacy BS4 Pattern | Bootstrap 5 Replacement |
| :--- | :--- |
| `ml-3`, `mr-auto`, `pl-2`, `pr-4` | `ms-3`, `me-auto`, `ps-2`, `pe-4` (RTL-safe logical spacing) |
| `text-left`, `text-right`, `float-left`, `float-right` | `text-start`, `text-end`, `float-start`, `float-end` |
| `data-toggle="modal"`, `data-target="#id"`, `data-dismiss="modal"` | `data-bs-toggle="modal"`, `data-bs-target="#id"`, `data-bs-dismiss="modal"` |
| `badge badge-primary badge-pill` | `badge text-bg-primary rounded-pill` |
| `form-group`, `form-row`, `custom-select`, `custom-control` | `mb-3`, `row g-3`, `form-select`, `form-check` |
| `btn-block` | Wrap in `<div class="d-grid"><button class="btn ...">` |
| `no-gutters` | `g-0` |
| `sr-only`, `sr-only-focusable` | `visually-hidden`, `visually-hidden-focusable` |
| `<button class="close">&times;</button>` | `<button type="button" class="btn-close" aria-label="Close"></button>` |
| `font-weight-bold`, `font-italic` | `fw-bold`, `fst-italic` |
| `embed-responsive embed-responsive-16by9` | `ratio ratio-16x9` |

### Canonical Bootstrap 5 SCSS Import Order

```scss
@import "bootstrap/scss/functions";
// Custom variable overrides go here:
$primary: #0e7490;
@import "bootstrap/scss/variables";
@import "bootstrap/scss/variables-dark";
@import "bootstrap/scss/maps";
@import "bootstrap/scss/mixins";
@import "bootstrap/scss/utilities";
@import "bootstrap/scss/root";
@import "bootstrap/scss/reboot";
@import "bootstrap/scss/grid";
@import "bootstrap/scss/buttons";
```

## 3. Safe Tailwind + Bootstrap Coexistence

Running Bootstrap and Tailwind in the same app without isolation breaks `.container`, `.collapse`, `.visible`, `.table`, `.shadow`, `.rounded`, and base link/button resets (Tailwind Preflight vs Bootstrap Reboot).

- **Tailwind v4 + Bootstrap**:
  ```css
  @layer theme, base, bootstrap, components, utilities;
  @import "bootstrap/dist/css/bootstrap.min.css" layer(bootstrap);
  @import "tailwindcss" prefix(tw);
  ```
- **Tailwind v3 + Bootstrap**:
  ```js
  export default {
    prefix: "tw-",
    corePlugins: { preflight: false },
    content: ["./src/**/*.{html,js,ts,jsx,tsx,vue}"],
  };
  ```
