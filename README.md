<p align="center">
  <img src="assets/logo.svg" width="96" height="96" alt="Antigravity UI logo" />
</p>

<h1 align="center">Antigravity UI</h1>

<p align="center">
  <b>Native, open-source Style, UI, Tailwind CSS, Bootstrap, WCAG 2.2 + APCA Accessibility &amp; Design Token Testing plugin for Google Antigravity.</b><br />
  13 sub-skills, 9 specialist sub-agents, 14 zero-dependency Python scripts, hybrid Chrome DevTools MCP live checks, executive PDF & HTML reports, safe diff autofixes, and PreToolUse quality hooks.
</p>

<p align="center">
  <a href="https://github.com/webdotpulse/Antigravity-ui/actions/workflows/ci.yml"><img src="https://github.com/webdotpulse/Antigravity-ui/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License: MIT" /></a>
  <a href="plugin.json"><img src="https://img.shields.io/badge/Google%20Antigravity-Native%20Plugin-0E7490" alt="Google Antigravity Native Plugin" /></a>
  <a href="tests/"><img src="https://img.shields.io/badge/tests-passing-brightgreen" alt="Tests" /></a>
</p>

---

**Antigravity UI** (`antigravity-ui`) brings end-to-end **Style/CSS**, **UI ergonomics**, **Tailwind CSS (v3 & v4)**, **Bootstrap (3, 4 & 5)**, **WCAG 2.2 + APCA accessibility & color contrast**, **responsive layout**, and **design-token testing** directly into **Google Antigravity** alongside [Antigravity Security](https://github.com/webdotpulse/Antigravity-security) and [Antigravity SEO](https://github.com/webdotpulse/Antigravity-seo).

Point it at your frontend repository (or a live local/staging URL) and it pairs Google Antigravity's parallel multi-agent workflows (`run_workflow` and `invoke_subagent`) with a zero-dependency Python 3.11-3.14 static analyzer suite and live Chrome DevTools MCP multi-viewport verification to deliver deterministic **0-100 UI Health Scores** (with per-rule saturation caps and `--fail-on-gate` CI enforcement), OASIS **SARIF v2.1.0** exports, searchable interactive **HTML dashboards**, safe unified-diff **autofix patches**, and multiset SQLite **UI posture drift tracking**.

## Highlights

- **Built Exclusively for Google Antigravity**: Native root `plugin.json`, `rules/AGENTS.md`, `.agents/skills.json`, 9 least-privilege `agents/ui-*.md` sub-agents, cross-platform `agy-ui` / `agy-ui.cmd` launchers, and 2 `PreToolUse` hooks (`hooks.json`) that validate SARIF v2.1.0 / `ui.yaml` / `ui-findings.json` and guard against accidental WCAG viewport zoom locks (`user-scalable=no`).
- **Tailwind CSS v3 & v4 Deep Auditor (`audit_tailwind.py`)**: Detects conflicting utilities within the same variant scope (`p-4 p-6`, `flex block`, `size-4 size-6`), duplicate classes, dynamic string interpolation JIT purge hazards (`` `bg-${color}-500` ``), v3->v4 deprecated utilities (`!p-4` -> `p-4!`, `bg-gradient-to-*` -> `bg-linear-to-*`, `*-opacity-*`, `@tailwind` directives), configured prefix support (`tw-` / `tw:`), `@apply` bloat, and unisolated **Tailwind + Bootstrap collisions**.
- **Bootstrap 3 / 4 / 5 Deep Auditor (`audit_bootstrap.py`)**: Validates 12-column grid hierarchy (with component-partial awareness for React/Vue/Blade subcomponents), per-breakpoint column span overflows (`> 12`), BS4->BS5 renamed/removed classes and `data-bs-*` attributes, component ARIA (`.btn-close`, `.modal`, `.navbar-toggler`), `.table-responsive`, and Bootstrap SCSS import order (`functions` -> `variables`).
- **Exact WCAG 2.2 + APCA Contrast & Accessibility Engine (`audit_a11y_contrast.py`)**: Deterministic luminance + APCA `Lc` math supporting `#hex`/`#rrggbbaa`, `rgba()`/`hsla()` alpha compositing, CSS Color 4 `oklch()`/`oklab()`, complete Tailwind v3/v4 palettes (including slash opacity `text-black/40` and `dark:` variant pairs), and Bootstrap 5 tokens, plus JSX-safe static checks for alt text, empty icon controls, focus rings, landmarks, heading skips, and form labels.
- **Dark-Mode Parity & Component Ergonomics (`audit_tokens.py`, `audit_components.py`)**: Diffs `:root`/`@theme` semantic tokens against dark-theme overrides, flags unpaired Tailwind `bg-white`/`text-gray-900` classes when dark mode is enabled, checks `<button>` inside `<form>` missing `type`, flex `truncate` without `min-w-0`, static `100vh` mobile traps, placeholder-only inputs, and unwrapped tables.
- **Hybrid Live Browser Verification + Unified Scoring (`/ui live`, `--merge-live`)**: Verifies horizontal overflow (`scrollWidth > clientWidth`), clipped text, broken images/fonts, touch-target sizing, and computed contrast across `375x812`, `768x1024`, `1280x800`, and `1440x900` in light/dark themes and merges findings directly into `ui-findings.json`, SARIF, HTML, and drift tracking.
- **Safe Autofix Patches & CI Scaffolding (`emit_patch.py`, `init_ui.py`)**: Previewable unified diffs for safe mechanical CSS/Tailwind/Bootstrap migrations plus `/ui init --ci` for stack-tailored `ui.yaml` and GitHub Actions SARIF Code Scanning workflows.
- **Executive PDF, HTML & SARIF Reporting (`ui_pdf_report.py`, `generate_ui_report.py`)**: Generates executive A4 PDF reports with cover page, inline SVG health gauge & pillar charts, contrast swatches, and automated quality review (`"status": "PASS"`) via headless Chromium, optional WeasyPrint, or the built-in pure-stdlib PDF 1.4 vector renderer — alongside OASIS SARIF v2.1.0 and searchable HTML dashboards.
- **Zero Third-Party Runtime Dependencies**: All 14 Python scripts run on pure Python 3.11-3.14 stdlib — instant execution with zero virtual-environment build step.

---

## Installation

### Requirements

- **Google Antigravity** (App 2.0, IDE, or `agy` CLI)
- **Python 3.11 to 3.14** (standard library only; zero external pip packages required)
- **Node.js 20+** (bundled with Google Antigravity; powers the fast-skip `PreToolUse` hook dispatcher)

### Option 1: Install via `install.sh` / `install.ps1` (Recommended)

**Linux & macOS:**

```bash
git clone --depth 1 https://github.com/webdotpulse/Antigravity-ui.git
bash Antigravity-ui/install.sh
```

**Windows (PowerShell):**

```powershell
git clone --depth 1 https://github.com/webdotpulse/Antigravity-ui.git
powershell -ExecutionPolicy Bypass -File Antigravity-ui\install.ps1
```

This installs the plugin bundle into `~/.gemini/config/plugins/antigravity-ui` and verifies health via `agy-ui doctor`.

### Option 2: Install via Antigravity CLI (`agy`)

```bash
agy plugin install https://github.com/webdotpulse/Antigravity-ui
~/.gemini/config/plugins/antigravity-ui/scripts/agy-ui doctor
```

---

## Quick Start Commands

| Command | Purpose |
| :--- | :--- |
| `/ui audit` | Full automated Style, UI, Tailwind, Bootstrap, a11y, token & component assessment |
| `/ui scan` | Phase 1: Deterministic monorepo-aware stack detection & aggregated static codebase scan |
| `/ui live` | Phase 3: Live rendered DOM, multi-viewport (`375px`-`1440px`), overflow, contrast & dark-mode check |
| `/ui report` | Phase 4: 0-100 UI Health Score, Executive Markdown, SARIF v2.1.0 & interactive HTML dashboard |
| `/ui drift baseline \| compare \| history` | Multiset SQLite UI posture baseline snapshots and PR regression gating |
| `/ui init [--ci]` | Scaffold stack-tailored `ui.yaml` and optional GitHub Actions SARIF quality gate workflow |
| `/ui fix` | Preview safe mechanical CSS/Tailwind/Bootstrap migration patches (`emit_patch.py`) |
| `/ui doctor` | Verify Python 3.11-3.14 runtime, manifests, hooks, launchers, skills, and sub-agents |
| `/ui style` | CSS/SCSS architecture, specificity, `!important`, custom properties & reduced motion |
| `/ui tailwind` | Tailwind CSS v3/v4 utility conflicts, JIT purge hazards, migration & Bootstrap collisions |
| `/ui bootstrap` | Bootstrap 3/4/5 12-column grid, BS4->BS5 migration, `data-bs-*`, ARIA & SCSS order |
| `/ui a11y` | WCAG 2.2 + APCA contrast calculator, focus indicators, landmarks & semantic HTML |
| `/ui responsive` | Breakpoint alignment, mobile overflow hazards, fluid type & touch target sizes |
| `/ui tokens` | Design token coverage, hardcoded color drift, dark-mode parity & z-index governance |
| `/ui components` | Interactive component states, form button safety, flex truncation, `100vh` traps & tables |

## Documentation

- [Command & Script Reference](docs/COMMANDS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [User Guide](docs/USER-GUIDE.md)
- [Security Policy](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## License

MIT License -- see [LICENSE](LICENSE). Maintained by **[webdotpulse](https://github.com/webdotpulse)** exclusively for Google Antigravity.
