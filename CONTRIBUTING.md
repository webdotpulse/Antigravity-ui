# Contributing to Antigravity UI

Thank you for contributing to **Antigravity UI**!

## Development Checks

Before opening a pull request, run all local verification gates:

```bash
./scripts/agy-ui doctor
./scripts/agy-ui run portability_check.py --strict
pytest tests/ -v
ruff check .
```

## Guidelines

1. **Zero Runtime Dependencies**: Keep all scripts under `scripts/` and `hooks/` pure Python 3.11-3.14 standard library.
2. **Google Antigravity Native Layout**: Keep `plugin.json` and `hooks.json` at the repository root, avoid symlinks in `skills/` and `agents/`, and keep rule files under 24 KB.
3. **Version Triangulation**: When bumping versions, update `plugin.json`, `pyproject.toml`, `CITATION.cff`, `install.sh`, `install.ps1`, and every `skills/*/SKILL.md` `metadata.version` together (enforced by `tests/test_manifest_consistency.py`).
4. **Tests First**: Add regression unit tests for every new CSS, Tailwind, Bootstrap, WCAG contrast, token, or hook rule.
