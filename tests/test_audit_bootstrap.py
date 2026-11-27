"""Tests for audit_bootstrap.py grid integrity, BS4->BS5 migration, JSX safety, partials & SCSS order."""

from __future__ import annotations

import json
from pathlib import Path

import audit_bootstrap


def test_bootstrap_grid_migration_and_a11y_findings(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"bootstrap": "^5.3.3"}}), encoding="utf-8")
    (tmp_path / "page.html").write_text(
        """
<!DOCTYPE html>
<html lang="en">
<body>
  <div class="row">
    <p>Unwrapped child</p>
  </div>
  <div class="container">
    <div class="row">
      <div class="col-md-7 ml-3 text-left">Left</div>
      <div class="col-md-6 badge-primary">Right</div>
    </div>
    <div class="col-md-4">Orphan col</div>
    <div class="btn btn-primary" data-toggle="modal" data-target="#m1">Open</div>
    <div class="modal" id="m1">
      <button type="button" class="btn-close"></button>
    </div>
    <button class="navbar-toggler" type="button"></button>
    <table class="table"><tr><td>Cell</td></tr></table>
    <div class="alert alert-warning alert-dismissible">Watch out</div>
  </div>
</body>
</html>
""",
        encoding="utf-8",
    )
    (tmp_path / "custom.scss").write_text(
        '@import "bootstrap/scss/variables";\n@import "bootstrap/scss/functions";\n',
        encoding="utf-8",
    )

    res = audit_bootstrap.audit_bootstrap_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "bs-row-outside-container" in rule_ids
    assert "bs-row-non-column-child" in rule_ids
    assert "bs-grid-column-overflow" in rule_ids
    assert "bs-orphan-column" in rule_ids
    assert "bs-v4-deprecated-class" in rule_ids
    assert "bs-v4-data-attribute" in rule_ids
    assert "bs-btn-non-semantic-element" in rule_ids
    assert "bs-btn-close-missing-label" in rule_ids
    assert "bs-modal-a11y-attrs" in rule_ids
    assert "bs-navbar-toggler-a11y" in rule_ids
    assert "bs-table-missing-responsive-wrapper" in rule_ids
    assert "bs-alert-dismissible-no-close" in rule_ids
    assert "bs-scss-import-order" in rule_ids


def test_clean_bootstrap5_passes_zero_findings(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"bootstrap": "^5.3.3"}}), encoding="utf-8")
    (tmp_path / "clean.html").write_text(
        """
<!DOCTYPE html>
<html lang="en">
<body>
  <main class="container">
    <div class="row g-3">
      <div class="col-md-6 ms-2 text-start">A</div>
      <div class="col-md-6">B</div>
    </div>
    <div class="table-responsive">
      <table class="table"><tr><td>OK</td></tr></table>
    </div>
    <button type="button" class="btn btn-primary" data-bs-toggle="modal" data-bs-target="#ok">Launch</button>
    <div class="modal" id="ok" tabindex="-1" aria-labelledby="okTitle">
      <button type="button" class="btn-close" aria-label="Close"></button>
    </div>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )
    res = audit_bootstrap.audit_bootstrap_project(tmp_path)
    assert res["total_findings"] == 0, res["findings"]


def test_bootstrap_jsx_arrow_function_and_partial_component_safety(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"bootstrap": "^5.3.3", "react": "^19.0.0"}}), encoding="utf-8")
    (tmp_path / "RowPartial.tsx").write_text(
        """
export function RowPartial({ onClose }: { onClose: () => void }) {
  return (
    <div className="row g-3">
      <div className="col-md-6">
        <button type="button" onClick={() => onClose()} className="btn-close"></button>
      </div>
    </div>
  );
}
""",
        encoding="utf-8",
    )
    res = audit_bootstrap.audit_bootstrap_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    # Top-level partial .row should NOT trigger false bs-row-outside-container
    assert "bs-row-outside-container" not in rule_ids
    # Arrow function onClick={() => onClose()} must NOT hide className="btn-close" after it
    assert "bs-btn-close-missing-label" in rule_ids
