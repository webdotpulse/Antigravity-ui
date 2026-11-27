"""Strict Antigravity frontmatter & bundle portability test."""

from __future__ import annotations

import json

import portability_check
import pytest


def test_portability_check_strict_passes(capsys: pytest.CaptureFixture[str]) -> None:
    rc = portability_check.main(["--strict", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0, f"Portability findings: {payload['findings']}"
    assert payload["skills_checked"] == 13
    assert payload["agents_checked"] == 9
    assert payload["errors"] == 0
    assert payload["warnings"] == 0
