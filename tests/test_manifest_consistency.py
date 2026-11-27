"""Manifest, count, version triangulation, ASCII PowerShell, and Google Antigravity schema invariants."""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_JSON = REPO_ROOT / "plugin.json"
CITATION_CFF = REPO_ROOT / "CITATION.cff"

ALLOWED_ANTIGRAVITY_PLUGIN_KEYS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}


def _count_skill_dirs() -> int:
    skills_dir = REPO_ROOT / "skills"
    return sum(1 for d in skills_dir.iterdir() if d.is_dir() and not d.is_symlink() and (d / "SKILL.md").is_file())


def _count_agent_files() -> int:
    agents_dir = REPO_ROOT / "agents"
    return sum(
        1
        for f in agents_dir.iterdir()
        if f.is_file() and not f.is_symlink() and f.suffix == ".md" and f.name.startswith("ui-")
    )


def _extract_count(text: str, unit: str) -> int:
    match = re.search(rf"(\d+)\s+{re.escape(unit)}", text)
    assert match, f"No '{unit}' count claim found in text"
    return int(match.group(1))


def test_plugin_json_conforms_to_antigravity_schema() -> None:
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    unknown = set(plugin) - ALLOWED_ANTIGRAVITY_PLUGIN_KEYS
    assert not unknown, f"Unknown plugin.json fields silently dropped by Antigravity: {sorted(unknown)}"
    assert plugin["name"] == "antigravity-ui"
    assert plugin["displayName"] == "Antigravity UI"
    assert len(plugin["description"]) < 500
    assert (REPO_ROOT / plugin["logo"]).is_file()
    prompts = plugin.get("suggestedPrompts", [])
    assert isinstance(prompts, list) and len(prompts) == 3
    assert all(isinstance(p, str) and p.strip() for p in prompts)
    author = plugin["author"]
    assert isinstance(author, dict) and author.get("name") == "webdotpulse" and author.get("url")


def test_plugin_json_counts_match_disk() -> None:
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    desc = plugin["description"]
    assert _extract_count(desc, "sub-skills") == _count_skill_dirs() == 13
    assert _extract_count(desc, "sub-agents") == _count_agent_files() == 9

    breakdown_match = re.search(r"(\d+)\s+sub-skills\s+\(([^)]+)\)", desc)
    assert breakdown_match
    parts = [int(n) for n in re.findall(r"(\d+)\s+(?:orchestrator|lifecycle|specialist)", breakdown_match.group(2))]
    assert sum(parts) == int(breakdown_match.group(1))


def test_version_triangulation() -> None:
    plugin = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    ver = plugin["version"]

    pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    py_m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_text, re.MULTILINE)
    assert py_m and py_m.group(1) == ver

    cit_m = re.search(r"^version:\s*(\S+)", CITATION_CFF.read_text(encoding="utf-8"), re.MULTILINE)
    assert cit_m and cit_m.group(1) == ver

    sh_m = re.search(r'REPO_TAG="\$\{AGY_UI_TAG:-([^}]+)\}"', (REPO_ROOT / "install.sh").read_text(encoding="utf-8"))
    assert sh_m and sh_m.group(1) == f"v{ver}"

    ps_m = re.search(r"else\s*\{\s*'([^']+)'\s*\}", (REPO_ROOT / "install.ps1").read_text(encoding="utf-8"))
    assert ps_m and ps_m.group(1) == f"v{ver}"

    for skill_md in sorted((REPO_ROOT / "skills").glob("*/SKILL.md")):
        m = re.search(r'^  version:\s*"([^"]+)"', skill_md.read_text(encoding="utf-8"), re.MULTILINE)
        assert m and m.group(1) == ver, f"Version mismatch in {skill_md}"


def test_orchestrator_lists_match_disk() -> None:
    text = (REPO_ROOT / "skills" / "ui" / "SKILL.md").read_text(encoding="utf-8")
    listed_skills = re.findall(r"^\d+\.\s+\*\*(ui-[a-z0-9-]+)\*\*", text, re.MULTILINE)
    assert len(listed_skills) == len(set(listed_skills))
    disk_skills = {d.name for d in (REPO_ROOT / "skills").iterdir() if d.is_dir() and (d / "SKILL.md").is_file()} - {"ui"}
    assert set(listed_skills) == disk_skills

    listed_agents = re.findall(r"^- `(ui-[a-z0-9-]+)`", text, re.MULTILINE)
    assert len(listed_agents) == len(set(listed_agents))
    disk_agents = {p.stem for p in (REPO_ROOT / "agents").glob("ui-*.md")}
    assert set(listed_agents) == disk_agents


def test_agents_md_script_inventory_matches_disk() -> None:
    disk_scripts = {p.name for p in (REPO_ROOT / "scripts").glob("*.py")}
    agents_md = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert _extract_count(agents_md, "Python execution scripts") == len(disk_scripts) == 14
    listed = set(re.findall(r"^\s{4}([a-z0-9_]+\.py)\s", agents_md, re.MULTILINE))
    assert listed == disk_scripts


def test_reference_files_are_not_orphaned() -> None:
    ref_files = list((REPO_ROOT / "skills").glob("*/references/*.md"))
    assert len(ref_files) == 3
    docs = [
        p.read_text(encoding="utf-8")
        for p in [*(REPO_ROOT / "skills").glob("*/SKILL.md"), *(REPO_ROOT / "agents").glob("*.md")]
    ]
    for ref in ref_files:
        assert any(ref.name in doc for doc in docs), f"Orphan reference file: {ref}"


def test_no_foreign_manifests_or_nested_plugin_json() -> None:
    for forbidden in (".claude-plugin", ".codex", ".opencode", ".antigravity-plugin", "commands"):
        assert not (REPO_ROOT / forbidden).exists(), f"Legacy directory must not exist: {forbidden}"

    nested = [
        p.relative_to(REPO_ROOT).as_posix()
        for p in REPO_ROOT.rglob("plugin.json")
        if p.resolve() != PLUGIN_JSON.resolve() and ".git" not in p.parts
    ]
    assert nested == []


def test_rules_fit_antigravity_budget_subagents_least_privilege_and_ascii_ps1() -> None:
    for rel in ("AGENTS.md", "rules/AGENTS.md"):
        size = (REPO_ROOT / rel).stat().st_size
        assert size <= 24_000, f"{rel} exceeds 24 KB Antigravity rule limit ({size} bytes)"

    for agent_md in (REPO_ROOT / "agents").glob("*.md"):
        head = agent_md.read_text(encoding="utf-8").split("---", 2)[1]
        assert "edit_file" not in head, f"UI subagent {agent_md.name} should remain read-only on source files"

    for win_script in (REPO_ROOT / "install.ps1", REPO_ROOT / "uninstall.ps1", REPO_ROOT / "scripts" / "agy-ui.cmd"):
        raw = win_script.read_bytes()
        assert all(b < 128 for b in raw), f"Windows script {win_script.name} must be pure ASCII"
