#!/usr/bin/env python3
"""Google Antigravity frontmatter & bundle linter for SKILL.md, agents/*.md, hooks & launchers."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_JSON = REPO_ROOT / "plugin.json"

_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,62}[a-z0-9]$")
_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---", re.DOTALL)


def _expected_version() -> str | None:
    try:
        return str(json.loads(PLUGIN_JSON.read_text(encoding="utf-8")).get("version", ""))
    except (OSError, json.JSONDecodeError):
        return None


def _find_skill_files() -> list[Path]:
    base = REPO_ROOT / "skills"
    if not base.is_dir():
        return []
    return sorted(base.rglob("SKILL.md"))


def _find_agent_files() -> list[Path]:
    base = REPO_ROOT / "agents"
    if not base.is_dir():
        return []
    return sorted(base.glob("*.md"))


def _find_symlinks() -> list[Path]:
    symlinks: list[Path] = []
    for folder in ("skills", "agents", "hooks", "scripts"):
        base = REPO_ROOT / folder
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_symlink():
                symlinks.append(p)
    return sorted(symlinks)


def _parse_frontmatter(text: str) -> dict[str, str] | None:
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return None

    body = m.group(1)
    fields: dict[str, str] = {}
    current_block_key: str | None = None
    block_lines: list[str] = []

    def _flush_block() -> None:
        nonlocal current_block_key, block_lines
        if current_block_key is not None and block_lines:
            fields[current_block_key] = "\n".join(block_lines).strip()
        current_block_key = None
        block_lines = []

    for line in body.splitlines():
        if not line.strip():
            continue
        if line.startswith((" ", "\t")):
            if current_block_key is not None:
                block_lines.append(line.strip())
            continue
        _flush_block()
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if value in {"", ">", ">-", "|", "|-"}:
            current_block_key = key
            fields[key] = ""
        else:
            fields[key] = value.strip("'\"")

    _flush_block()
    return fields


def check_one(path: Path, expected_version: str | None = None) -> list[dict[str, str]]:
    """Validate a single ``SKILL.md`` file and return findings."""
    findings: list[dict[str, str]] = []
    try:
        relpath = path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        relpath = str(path)

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [{"severity": "error", "path": relpath, "rule": "io-error", "message": f"cannot read: {exc}"}]

    frontmatter = _parse_frontmatter(text)
    if frontmatter is None:
        return [
            {
                "severity": "error",
                "path": relpath,
                "rule": "no-frontmatter",
                "message": "SKILL.md must open with a YAML --- block",
            }
        ]

    name = frontmatter.get("name", "").strip()
    if not name:
        findings.append(
            {"severity": "error", "path": relpath, "rule": "missing-name", "message": "frontmatter must declare 'name'"}
        )
    elif not _NAME_RE.match(name):
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "name-not-kebab-case",
                "message": f"name {name!r} must be lowercase kebab-case (2..64 chars)",
            }
        )

    description = frontmatter.get("description", "").strip()
    if not description:
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "missing-description",
                "message": "frontmatter must declare 'description'",
            }
        )
    elif len(description) > 1024:
        findings.append(
            {
                "severity": "warning",
                "path": relpath,
                "rule": "long-description",
                "message": f"description is {len(description)} chars (recommended <= 1024)",
            }
        )

    tools = frontmatter.get("tools", "")
    if tools and "#" in tools:
        findings.append(
            {
                "severity": "warning",
                "path": relpath,
                "rule": "tools-has-inline-comment",
                "message": "inline comment in tools field; move comments below frontmatter",
            }
        )

    metadata = frontmatter.get("metadata", "")
    if metadata:
        ver_match = re.search(r'version:\s*["\']?([^"\'\n]+)["\']?', metadata)
        if not ver_match:
            findings.append(
                {
                    "severity": "info",
                    "path": relpath,
                    "rule": "metadata-without-version",
                    "message": "metadata block present without version field",
                }
            )
        elif expected_version and ver_match.group(1).strip() != expected_version:
            findings.append(
                {
                    "severity": "error",
                    "path": relpath,
                    "rule": "version-mismatch",
                    "message": f"metadata.version {ver_match.group(1)!r} != plugin.json {expected_version!r}",
                }
            )

    return findings


def check_agent(path: Path) -> list[dict[str, str]]:
    """Validate a single ``agents/*.md`` native Google Antigravity subagent definition."""
    findings: list[dict[str, str]] = []
    try:
        relpath = path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        relpath = str(path)

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [{"severity": "error", "path": relpath, "rule": "io-error", "message": f"cannot read: {exc}"}]

    frontmatter = _parse_frontmatter(text)
    if frontmatter is None:
        return [
            {
                "severity": "error",
                "path": relpath,
                "rule": "no-frontmatter",
                "message": "agent file must open with a YAML --- block",
            }
        ]

    name = frontmatter.get("name", "").strip()
    if not name or not _NAME_RE.match(name):
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "invalid-agent-name",
                "message": f"agent name {name!r} must match filename stem and be kebab-case",
            }
        )
    elif name != path.stem:
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "agent-name-stem-mismatch",
                "message": f"agent name {name!r} does not match file stem {path.stem!r}",
            }
        )

    if not frontmatter.get("description", "").strip():
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "missing-description",
                "message": "agent frontmatter must declare 'description'",
            }
        )
    if frontmatter.get("subagent", "").lower() != "true":
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "subagent-flag",
                "message": "agent frontmatter must declare 'subagent: true'",
            }
        )
    if frontmatter.get("mainAgent", "").lower() != "false":
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "main-agent-flag",
                "message": "agent frontmatter must declare 'mainAgent: false'",
            }
        )
    if not frontmatter.get("tools", "").strip():
        findings.append(
            {
                "severity": "error",
                "path": relpath,
                "rule": "missing-tools",
                "message": "agent frontmatter must declare an explicit least-privilege 'tools' list",
            }
        )

    return findings


def check_bundle_integrity() -> list[dict[str, str]]:
    """Verify hooks.json targets, rule file byte budgets, and cross-platform launchers."""
    findings: list[dict[str, str]] = []

    hooks_json = REPO_ROOT / "hooks.json"
    if hooks_json.is_file():
        try:
            hooks_cfg = json.loads(hooks_json.read_text(encoding="utf-8"))
            for hook_name, events in hooks_cfg.items():
                if not isinstance(events, dict):
                    continue
                for entries in events.values():
                    if not isinstance(entries, list):
                        continue
                    for entry in entries:
                        for hook in entry.get("hooks", []):
                            cmd = str(hook.get("command", ""))
                            for rel_ref in re.findall(r"\./[A-Za-z0-9_./-]+", cmd):
                                target = (REPO_ROOT / rel_ref[2:]).resolve()
                                if not target.is_file():
                                    findings.append(
                                        {
                                            "severity": "error",
                                            "path": "hooks.json",
                                            "rule": "missing-hook-script",
                                            "message": f"Hook '{hook_name}' references missing script '{rel_ref}'.",
                                        }
                                    )
        except (OSError, json.JSONDecodeError) as exc:
            findings.append(
                {
                    "severity": "error",
                    "path": "hooks.json",
                    "rule": "invalid-hooks-json",
                    "message": f"hooks.json cannot be parsed: {exc}",
                }
            )

    for rel in ("AGENTS.md", "rules/AGENTS.md"):
        p = REPO_ROOT / rel
        if p.is_file() and p.stat().st_size > 24_000:
            findings.append(
                {
                    "severity": "error",
                    "path": rel,
                    "rule": "rule-budget-exceeded",
                    "message": f"{rel} exceeds 24,000-byte Antigravity rule limit ({p.stat().st_size} bytes).",
                }
            )

    for launcher_rel in ("scripts/agy-ui", "scripts/agy-ui.cmd"):
        if not (REPO_ROOT / launcher_rel).is_file():
            findings.append(
                {
                    "severity": "warning",
                    "path": launcher_rel,
                    "rule": "missing-launcher",
                    "message": f"Expected cross-platform launcher '{launcher_rel}' is missing.",
                }
            )

    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Google Antigravity frontmatter & bundle lint for SKILL.md, agents/*.md, and hooks."
    )
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors.")
    args = parser.parse_args(argv)

    expected_ver = _expected_version()
    skill_paths = _find_skill_files()
    agent_paths = _find_agent_files()
    all_findings: list[dict[str, str]] = []

    for sym in _find_symlinks():
        all_findings.append(
            {
                "severity": "error",
                "path": sym.relative_to(REPO_ROOT).as_posix(),
                "rule": "posix-symlink",
                "message": "POSIX symlinks break Windows git checkouts; use real directories/files.",
            }
        )

    for path in skill_paths:
        all_findings.extend(check_one(path, expected_version=expected_ver))
    for path in agent_paths:
        all_findings.extend(check_agent(path))
    all_findings.extend(check_bundle_integrity())

    errors = sum(1 for f in all_findings if f["severity"] == "error")
    warnings = sum(1 for f in all_findings if f["severity"] == "warning")
    infos = sum(1 for f in all_findings if f["severity"] == "info")

    if args.json:
        json.dump(
            {
                "skills_checked": len(skill_paths),
                "agents_checked": len(agent_paths),
                "errors": errors,
                "warnings": warnings,
                "info": infos,
                "findings": all_findings,
            },
            sys.stdout,
            indent=2,
        )
        sys.stdout.write("\n")
    else:
        print(f"Portability lint: {len(skill_paths)} SKILL.md + {len(agent_paths)} agent files checked")
        print(f"  errors:   {errors}")
        print(f"  warnings: {warnings}")
        print(f"  info:     {infos}")
        for f in all_findings:
            print(f"  [{f['severity']:<8}] {f['path']} :: {f['rule']} - {f['message']}")

    return 1 if (errors > 0 or (args.strict and warnings > 0)) else 0


if __name__ == "__main__":
    sys.exit(main())
