# Antigravity UI: Google Antigravity Agent & Contributor Instructions

## Project Overview

**Antigravity UI** (`antigravity-ui`) is a native Google Antigravity plugin for testing and auditing **Style/CSS**, **UI ergonomics**, **Tailwind CSS (v3 & v4)**, **Bootstrap (3, 4 & 5)**, **WCAG 2.2 + APCA accessibility & color contrast**, **responsive layout integrity**, and **design-system tokens**.

It follows the 3-layer architecture (directive, parallel sub-agent orchestration, deterministic stdlib execution + live Chrome DevTools MCP verification) with **13 sub-skills** (1 orchestrator + 5 lifecycle + 7 specialist), **9 sub-agents**, **14 Python execution scripts** (zero third-party runtime dependencies), and **2 PreToolUse hooks**.

## Architecture

```text
Antigravity-ui/
  plugin.json                        # Native Google Antigravity plugin manifest (v1.0.0)
  hooks.json                         # Native PreToolUse command & deliverable/a11y hooks
  AGENTS.md                          # Workspace contributor & agent instructions (this file)
  rules/
    AGENTS.md                        # Always-on plugin rule active when installed globally
  .agents/
    skills.json                      # Workspace skill discovery manifest for repo development
  assets/
    logo.svg                         # Square 128x128 plugin icon for Antigravity UI
  skills/                            # 13 sub-skills (flat real directories, zero symlinks)
    ui/                              # Main orchestrator skill (SKILL.md + 3 references)
    ui-scan/SKILL.md                 # Phase 1 stack detection & full deterministic static scan
    ui-audit/SKILL.md                # Phase 2 parallel multi-agent UI & framework audit
    ui-live/SKILL.md                 # Phase 3 live Chrome DevTools / browser viewport verification
    ui-report/SKILL.md               # Phase 4 0-100 UI Health Score, SARIF v2.1.0 & HTML report
    ui-drift/SKILL.md                # SQLite UI quality baseline & PR regression monitor
    ui-style/SKILL.md                # CSS/SCSS architecture, cascade, specificity & modern CSS
    ui-tailwind/SKILL.md             # Tailwind CSS v3/v4 conflicts, purge safety & v4 migration
    ui-bootstrap/SKILL.md            # Bootstrap 3/4/5 grid integrity, components & BS5 migration
    ui-a11y/SKILL.md                 # WCAG 2.2 + APCA contrast math, focus, landmarks & ARIA
    ui-responsive/SKILL.md           # Breakpoints, horizontal overflow, fluid type & touch targets
    ui-tokens/SKILL.md               # Design tokens, dark-mode parity & magic-value cleanup
    ui-components/SKILL.md           # Component states, form ergonomics & visual hierarchy
  agents/                            # 9 native Antigravity subagents (subagent: true)
    ui-recon.md                      # Frontend & CSS framework stack cartographer
    ui-style.md                      # CSS/SCSS cascade, specificity & animation analyst
    ui-tailwind.md                   # Tailwind CSS v3/v4 utility & migration analyst
    ui-bootstrap.md                  # Bootstrap 3/4/5 grid, utility & component analyst
    ui-a11y.md                       # WCAG 2.2 + APCA accessibility & color contrast analyst
    ui-responsive.md                 # Responsive breakpoint, overflow & layout analyst
    ui-tokens.md                     # Design token, theme parity & consistency analyst
    ui-components.md                 # Interactive component states & UI ergonomics analyst
    ui-live-verifier.md              # Live DOM, computed style & viewport verifier (MCP)
  hooks/                             # PreToolUse safety, schema & a11y guard hooks
    run-python-hook.js               # Fast Node pre-filter + cross-platform Python dispatcher
    guard-ui-command.py              # Blocks destructive wipes and unapproved global installs
    validate-ui-deliverable.py       # Validates SARIF v2.1.0, findings JSON, ui.yaml & zoom a11y
  scripts/                           # 14 Python execution scripts + POSIX/Windows launchers
    agy-ui                           # Bash runtime launcher (Python 3.11-3.14 discovery)
    agy-ui.cmd                       # Windows batch runtime launcher (Python 3.11-3.14 discovery)
    audit_a11y_contrast.py           # Exact WCAG 2.2 + APCA contrast engine & static a11y scanner
    audit_bootstrap.py               # Bootstrap 3/4/5 grid, migration, ARIA & SCSS auditor
    audit_components.py              # Component ergonomics, form buttons, flex truncation & 100vh
    audit_css.py                     # CSS/SCSS specificity, !important, custom props & bloat scanner
    audit_tailwind.py                # Tailwind v3/v4 conflict, purge-hazard, migration & collision linter
    audit_tokens.py                  # Design token drift, dark-mode parity, breakpoints & touch targets
    detect_ui_stack.py               # Monorepo-aware Frontend, Tailwind, Bootstrap & token stack detector
    emit_patch.py                    # Dry-run/apply unified diff generator for safe mechanical fixes
    generate_ui_report.py            # Capped 0-100 Scorer, --merge-live, CI gates, SARIF, HTML & PDF
    init_ui.py                       # Stack-tailored ui.yaml & GitHub Actions workflow scaffolder
    portability_check.py             # Antigravity frontmatter, hooks, rule-budget & launcher linter
    runtime.py                       # Runtime dispatcher, doctor, flow YAML, globs, JSX mask & suppressions
    ui_drift.py                      # Multiset SQLite UI quality baseline & regression gating engine
    ui_pdf_report.py                 # Executive A4 PDF report generator (Chromium/WeasyPrint/stdlib) & reviewer
```

## Development & Verification Commands

Run all validation gates before committing changes:

```bash
# 1. Run strict frontmatter & bundle spec linter
./scripts/agy-ui run portability_check.py --strict

# 2. Verify runtime health
./scripts/agy-ui doctor

# 3. Run full pytest suite and ruff lint
uv run pytest tests/ -v
uv run ruff check .
```

## Canonical Conventions

- **Google Antigravity Exclusive**: Place `plugin.json` and `hooks.json` strictly at the repository root. Never add foreign harness manifests.
- **Zero Symlinks**: Keep `skills/*` and `agents/*` as real directories and files so Windows `git clone` checkouts work identically to Linux and macOS.
- **Canonical Launcher Path**: Every skill and subagent references `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run <script.py>` with documented local-checkout substitution (`./scripts/agy-ui`) and Windows launcher (`scripts/agy-ui.cmd`).
- **Rule Budget**: Keep `AGENTS.md` and `rules/AGENTS.md` well below Antigravity's `24,000`-byte per-file rule cap.
