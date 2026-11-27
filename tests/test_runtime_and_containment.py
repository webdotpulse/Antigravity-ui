"""Tests for runtime.py path containment, YAML parsing, globbing, JSX masking, suppressions & doctor."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import runtime


def test_python_version_supported() -> None:
    ok, ver = runtime.check_python_version()
    assert ok is True
    assert ver.startswith("3.")


def test_resolve_within_blocks_escapes(tmp_path: Path) -> None:
    safe_file = tmp_path / "ok.py"
    safe_file.write_text("# ok\n", encoding="utf-8")
    assert runtime.resolve_within(tmp_path, "ok.py") == safe_file.resolve()

    for bad in ("", ".", "../secret.py", "/etc/passwd", "C:\\Windows\\win.ini", "a/../../outside.py"):
        with pytest.raises(ValueError):
            runtime.resolve_within(tmp_path, bad)

    if os.name == "posix":
        outside = tmp_path.parent / "outside_escape_test.txt"
        link = tmp_path / "escape_link"
        link.symlink_to(outside)
        with pytest.raises(ValueError):
            runtime.resolve_within(tmp_path, "escape_link")


def test_load_ui_config_merges_block_and_flow_yaml(tmp_path: Path) -> None:
    (tmp_path / "ui.yaml").write_text(
        """
accessibility:
  wcag_level: AAA # strict target
thresholds:
  min_health_score: 90
  fail_on: {critical: 1, high: 2}
target:
  themes: [light, dark]
ignore_rules: [css-id-selector, tw-duplicate-class]
""",
        encoding="utf-8",
    )
    cfg = runtime.load_ui_config(tmp_path)
    assert cfg["_config_file"] == "ui.yaml"
    assert cfg["accessibility"]["wcag_level"] == "AAA"
    assert cfg["thresholds"]["min_health_score"] == 90
    assert cfg["thresholds"]["fail_on"] == {"critical": 1, "high": 2}
    assert cfg["target"]["themes"] == ["light", "dark"]
    assert cfg["ignore_rules"] == ["css-id-selector", "tw-duplicate-class"]
    assert cfg["reporting"]["sarif"] is True


def test_glob_matching_and_scope_exclude_include(tmp_path: Path) -> None:
    assert runtime.match_glob_path("app.min.css", "**/*.min.css") is True
    assert runtime.match_glob_path("src/legacy/old.css", "src/legacy/**") is True
    assert runtime.match_glob_path("src/app.css", "src/legacy/**") is False

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "keep.css").write_text(".a { color: red; }\n", encoding="utf-8")
    (tmp_path / "src" / "legacy").mkdir()
    (tmp_path / "src" / "legacy" / "skip.css").write_text(".b { color: blue; }\n", encoding="utf-8")
    (tmp_path / "ui.yaml").write_text(
        "scope:\n  exclude:\n    - 'src/legacy/**'\n",
        encoding="utf-8",
    )
    cfg = runtime.load_ui_config(tmp_path)
    files = runtime.iter_project_files(tmp_path, frozenset({".css"}), config=cfg)
    assert [p.relative_to(tmp_path).as_posix() for p in files] == ["src/keep.css"]


def test_mask_jsx_expressions_preserves_lines_and_attrs() -> None:
    src = '<button\n  onClick={() => save(a > b)}\n  className="btn-close"\n  aria-label="Close"\n></button>\n'
    masked = runtime.mask_jsx_expressions(src, suffix=".tsx")
    assert masked.count("\n") == src.count("\n")
    assert 'class="btn-close"' in masked
    assert 'aria-label="Close"' in masked
    assert "=>" not in masked


def test_inline_and_config_suppressions(tmp_path: Path) -> None:
    css = tmp_path / "app.css"
    css.write_text(
        "/* agy-ui-disable-next-line css-id-selector */\n"
        "#hero { color: red; }\n"
        ".other { z-index: 99999; } /* agy-ui-disable-line css-magic-z-index */\n",
        encoding="utf-8",
    )
    findings = [
        {"rule_id": "css-id-selector", "file": "app.css", "line": 2, "severity": "medium", "message": "id"},
        {"rule_id": "css-magic-z-index", "file": "app.css", "line": 3, "severity": "medium", "message": "z"},
        {"rule_id": "css-tiny-font-size", "file": "app.css", "line": 2, "severity": "medium", "message": "font"},
    ]
    kept = runtime.filter_findings(findings, tmp_path, {"ignore_rules": ["css-tiny-font-size"]})
    assert kept == []


def test_runtime_doctor_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert runtime.main(["version"]) == 0
    assert capsys.readouterr().out.strip() == "1.0.0"

    assert runtime.main(["doctor", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["plugin"] == "antigravity-ui"
    assert payload["zero_third_party_deps"] is True
    assert payload["windows_launcher_present"] is True
