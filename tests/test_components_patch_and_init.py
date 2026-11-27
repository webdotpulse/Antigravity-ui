"""Tests for audit_components.py, emit_patch.py, and init_ui.py."""

from __future__ import annotations

import json
from pathlib import Path

import audit_components
import emit_patch
import init_ui
import runtime


def test_audit_components_detects_form_truncation_100vh_placeholder_and_tables(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"tailwindcss": "^4.0.0", "react": "^19.0.0"}}), encoding="utf-8")
    (tmp_path / "Hero.tsx").write_text(
        """
export function Hero() {
  return (
    <section className="min-h-screen">
      <div className="flex items-center">
        <span className="truncate">Very long title</span>
      </div>
      <form>
        <input placeholder="Search..." />
        <button onClick={() => console.log("hi")}>Toggle</button>
      </form>
      <table><tbody><tr><td>Data</td></tr></tbody></table>
    </section>
  );
}
""",
        encoding="utf-8",
    )
    (tmp_path / "layout.css").write_text(".full { height: 100vh; }\n", encoding="utf-8")

    res = audit_components.audit_components_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "component-button-missing-type" in rule_ids
    assert "component-flex-truncate-no-min-w-0" in rule_ids
    assert "component-100vh-mobile-trap" in rule_ids
    assert "component-placeholder-only-input" in rule_ids
    assert "component-unwrapped-table" in rule_ids


def test_emit_patch_dry_run_and_apply_for_tw_v4_bs5_and_css(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"tailwindcss": "^4.0.0", "bootstrap": "^5.3.3"}}),
        encoding="utf-8",
    )
    html_file = tmp_path / "index.html"
    html_file.write_text(
        '<div class="flex-grow flex-grow !p-4 bg-gradient-to-r ml-3 text-left" data-toggle="modal">Hi</div>\n',
        encoding="utf-8",
    )
    css_file = tmp_path / "legacy.css"
    css_file.write_text(".box { word-wrap: break-word; page-break-inside: avoid; }\n", encoding="utf-8")

    # Dry-run leaves disk untouched
    dry = emit_patch.generate_ui_patch(tmp_path, apply=False)
    assert dry["applied"] is False
    assert dry["files_modified"] == 2
    assert "grow p-4! bg-linear-to-r ms-3 text-start" in dry["diff"]
    assert "data-bs-toggle" in dry["diff"]
    assert "overflow-wrap: break-word" in dry["diff"]
    assert "flex-grow" in html_file.read_text(encoding="utf-8")

    # Apply mutates cleanly
    applied = emit_patch.generate_ui_patch(tmp_path, apply=True)
    assert applied["applied"] is True
    updated_html = html_file.read_text(encoding="utf-8")
    assert 'class="grow p-4! bg-linear-to-r ms-3 text-start"' in updated_html
    assert 'data-bs-toggle="modal"' in updated_html
    updated_css = css_file.read_text(encoding="utf-8")
    assert "overflow-wrap: break-word;" in updated_css
    assert "break-inside: avoid;" in updated_css


def test_init_ui_scaffolds_tailored_yaml_and_ci_workflow(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"react": "^19.0.0", "tailwindcss": "^4.1.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "app.css").write_text('@import "tailwindcss";\n.dark { color: white; }\n', encoding="utf-8")

    res = init_ui.scaffold_ui_project(tmp_path, include_ci=True, target_url="http://localhost:5173")
    assert "ui.yaml" in res["written"]
    assert ".github/workflows/antigravity-ui.yml" in res["written"]

    cfg = runtime.load_ui_config(tmp_path)
    assert cfg["target"]["url"] == "http://localhost:5173"
    assert cfg["frameworks"]["tailwind"] == "v4"
    assert "dark" in cfg["target"]["themes"]

    wf_text = (tmp_path / ".github" / "workflows" / "antigravity-ui.yml").read_text(encoding="utf-8")
    assert "upload-sarif" in wf_text
    assert "--fail-on-gate" in wf_text

    # Re-running without --force skips existing files
    res2 = init_ui.scaffold_ui_project(tmp_path, include_ci=True)
    assert res2["written"] == []
    assert set(res2["skipped"]) == {"ui.yaml", ".github/workflows/antigravity-ui.yml"}
