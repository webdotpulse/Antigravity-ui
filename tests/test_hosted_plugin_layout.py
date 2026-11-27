"""Plugin bundle layout, canonical launcher path, and install/uninstall roundtrip tests."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = REPO_ROOT / "scripts" / "agy-ui"
CANONICAL = '"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui"'
BARE_INVOCATION = re.compile(r"(?<![A-Za-z0-9_/.`\"])agy-ui (?:run|doctor|version)\b")


def test_launcher_exists_and_uses_local_runtime() -> None:
    assert LAUNCHER.is_file()
    assert (REPO_ROOT / "scripts" / "agy-ui.cmd").is_file()
    if os.name == "posix":
        assert LAUNCHER.stat().st_mode & 0o111
    text = LAUNCHER.read_text(encoding="utf-8")
    assert 'runtime="${launcher_dir}/runtime.py"' in text
    assert "/../scripts/" not in text


def test_skills_and_subagents_use_canonical_launcher_path() -> None:
    carriers: list[str] = []
    offenders: list[str] = []
    for folder in ("skills", "agents", "rules"):
        for md in sorted((REPO_ROOT / folder).rglob("*.md")):
            rel = md.relative_to(REPO_ROOT).as_posix()
            text = md.read_text(encoding="utf-8")
            if CANONICAL in text:
                carriers.append(rel)
            for m in BARE_INVOCATION.finditer(text):
                offenders.append(f"{rel}: {m.group(0)}")

    assert not offenders, f"Bare agy-ui invocations found: {offenders}"
    assert "skills/ui/SKILL.md" in carriers
    assert "agents/ui-recon.md" in carriers
    assert "rules/AGENTS.md" in carriers
    assert len(carriers) >= 20


@pytest.mark.skipif(os.name != "posix", reason="Bash launcher test runs on POSIX")
def test_launcher_doctor_json_succeeds() -> None:
    res = subprocess.run(
        ["bash", str(LAUNCHER), "doctor", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(res.stdout)
    assert payload["status"] == "ok"
    assert payload["skills_count"] == 13
    assert payload["agents_count"] == 9
    assert payload["scripts_count"] == 14
    assert payload["windows_launcher_present"] is True
    assert payload["pdf_engines"]["stdlib"] is True
    assert payload["hooks_present"] is True


@pytest.mark.skipif(os.name != "posix", reason="POSIX installer roundtrip test")
def test_install_and_uninstall_roundtrip(tmp_path: Path) -> None:
    env = {**os.environ, "HOME": str(tmp_path)}
    env.pop("AGY_UI_TAG", None)

    install_res = subprocess.run(
        ["bash", str(REPO_ROOT / "install.sh")],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "installed successfully" in install_res.stdout

    installed_dir = tmp_path / ".gemini" / "config" / "plugins" / "antigravity-ui"
    assert (installed_dir / "plugin.json").is_file()
    assert (installed_dir / "hooks.json").is_file()
    assert (installed_dir / "rules" / "AGENTS.md").is_file()
    assert len(list((installed_dir / "skills").glob("*/SKILL.md"))) == 13
    assert len(list((installed_dir / "agents").glob("ui-*.md"))) == 9

    uninstall_res = subprocess.run(
        ["bash", str(REPO_ROOT / "uninstall.sh")],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "uninstalled" in uninstall_res.stdout
    assert not installed_dir.exists()
