"""Tests for audit_tailwind.py conflicts, purge hazards, v3->v4 migration, prefixing & coexistence."""

from __future__ import annotations

import json
from pathlib import Path

import audit_tailwind


def test_tailwind_conflicts_vs_non_conflicts(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"tailwindcss": "^4.0.0"}}), encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.css").write_text("@tailwind base;\n@tailwind utilities;\n", encoding="utf-8")
    (tmp_path / "src" / "Card.tsx").write_text(
        """
export function Card({ tone, active }: { tone: string; active: boolean }) {
  const dynamic = `bg-${tone}-500 text-white`;
  return (
    <div className="p-4 p-6 flex block text-sm text-red-500 text-center flex-grow bg-opacity-50 p-4 focus:outline-none !mt-2 bg-gradient-to-r shadow-sm">
      <button className="md:p-2 md:p-4 hover:bg-blue-500 bg-red-500 border-1 border-gray-200 bg-[url('/noise.svg')] size-4 size-6">Save</button>
      <span className={active ? "px-2 px-4" : "px-2"}>Badge</span>
    </div>
  );
}
""",
        encoding="utf-8",
    )

    res = audit_tailwind.audit_tailwind_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "tw-v4-legacy-directive" in rule_ids
    assert "tw-dynamic-class-purge-hazard" in rule_ids
    assert "tw-conflicting-classes" in rule_ids
    assert "tw-duplicate-class" in rule_ids
    assert "tw-deprecated-utility" in rule_ids
    assert "tw-legacy-opacity-utility" in rule_ids
    assert "tw-focus-outline-removed" in rule_ids
    assert "tw-v4-leading-important" in rule_ids
    assert "tw-v4-deprecated-gradient" in rule_ids
    assert "tw-v4-scale-rename" in rule_ids

    conflict_msgs = [f["message"] for f in res["findings"] if f["rule_id"] == "tw-conflicting-classes"]
    # Non-conflicting pairs must NOT trigger false conflicts
    assert not any("text-sm" in m and "text-red-500" in m for m in conflict_msgs)
    assert not any("border-1" in m and "border-gray-200" in m for m in conflict_msgs)
    assert not any("bg-red-500" in m and "bg-[url(" in m for m in conflict_msgs)
    # Real conflicts MUST be caught (including size-* and JSX ternary)
    assert any("padding" in m and "p-4" in m and "p-6" in m for m in conflict_msgs)
    assert any("display" in m and "flex" in m and "block" in m for m in conflict_msgs)
    assert any("'md:'" in m and "md:p-2" in m for m in conflict_msgs)
    assert any("size" in m and "size-4" in m and "size-6" in m for m in conflict_msgs)
    assert any("padding-x" in m and "px-2" in m and "px-4" in m for m in conflict_msgs)


def test_prefixed_tailwind_still_detects_conflicts(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"tailwindcss": "^3.4.0"}}), encoding="utf-8")
    (tmp_path / "tailwind.config.js").write_text(
        "module.exports = { prefix: 'tw-', content: ['./src/**/*.html'] };\n",
        encoding="utf-8",
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "index.html").write_text('<div class="tw-p-4 tw-p-6 tw-flex-grow">Hi</div>\n', encoding="utf-8")
    res = audit_tailwind.audit_tailwind_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "tw-conflicting-classes" in rule_ids
    assert "tw-deprecated-utility" in rule_ids


def test_tailwind_and_bootstrap_collision_flagged(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"tailwindcss": "^3.4.0", "bootstrap": "^5.3.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "index.html").write_text('<div class="container d-flex flex shadow">Mixed</div>\n', encoding="utf-8")
    res = audit_tailwind.audit_tailwind_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "tw-bootstrap-coexistence-unisolated" in rule_ids
    assert "tw-bootstrap-class-collision" in rule_ids
    assert "tw-bootstrap-mixed-element" in rule_ids
