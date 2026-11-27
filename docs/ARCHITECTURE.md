# Antigravity UI Architecture

Antigravity UI mirrors the 3-layer native plugin architecture established by `Antigravity-security` and `Antigravity-seo`:

1. **Directive Layer (`rules/AGENTS.md`, `skills/*/SKILL.md`, `skills/ui/references/*.md`)**:
   Progressive-disclosure skills guide the orchestrator and domain workflows without flooding context.
2. **Parallel Multi-Agent Layer (`agents/ui-*.md`)**:
   9 least-privilege specialist sub-agents (`ui-recon`, `ui-style`, `ui-tailwind`, `ui-bootstrap`, `ui-a11y`, `ui-responsive`, `ui-tokens`, `ui-components`, `ui-live-verifier`) execute in parallel via `run_workflow` or `invoke_subagent`. None hold `edit_file`, preventing silent source mutations during audits.
3. **Deterministic Execution + Hybrid Live Layer (`scripts/*.py` + `chrome-devtools-mcp`)**:
   14 pure-stdlib Python 3.11-3.14 scripts (dispatched via POSIX `scripts/agy-ui` or Windows `scripts/agy-ui.cmd`) produce reproducible JSON, capped 0-100 UI Health Scores, CI gate decisions, OASIS SARIF v2.1.0, searchable interactive HTML dashboards, reviewed executive A4 PDF reports (via headless Chromium, optional WeasyPrint, or pure-stdlib PDF 1.4 vector fallback), previewable unified-diff patches, project scaffolding, and multiset SQLite drift snapshots. When a dev server or live URL is present, `ui-live-verifier` pairs those deterministic findings with live rendered DOM and multi-viewport (`375px`-`1440px`) checks via `chrome-devtools-mcp` and merges them via `--merge-live`.
