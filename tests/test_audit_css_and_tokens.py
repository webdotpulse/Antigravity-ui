"""Tests for audit_css.py and audit_tokens.py deterministic style, token, dark-mode & responsive checks."""

from __future__ import annotations

from pathlib import Path

import audit_css
import audit_tokens


def test_specificity_calculation() -> None:
    assert audit_css.compute_specificity("#nav .item > a:hover::after") == (1, 2, 2)
    assert audit_css.compute_specificity(":where(.card) .title") == (0, 1, 0)


def test_audit_css_detects_architecture_defects(tmp_path: Path) -> None:
    (tmp_path / "styles.css").write_text(
        """
@import "legacy.css";
#header .nav .item .link .icon {
  color: var(--missing-brand);
  z-index: 99999;
  font-size: 10px;
  clip: rect(0, 0, 0, 0);
  transition: opacity 200ms ease;
  margin: 4px !important;
  padding: 4px !important;
  border: 0 !important;
  top: 0 !important;
}
.btn:focus {
  outline: none;
  box-shadow: none;
}
.card { padding: 8px; padding: 12px; }
.card { border: 1px solid #ccc; }
""",
        encoding="utf-8",
    )
    res = audit_css.audit_css_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "css-import-waterfall" in rule_ids
    assert "css-id-selector" in rule_ids
    assert "css-important-overuse" in rule_ids
    assert "css-magic-z-index" in rule_ids
    assert "css-tiny-font-size" in rule_ids
    assert "css-deprecated-property" in rule_ids
    assert "css-focus-outline-removed" in rule_ids
    assert "css-duplicate-selector" in rule_ids
    assert "css-duplicate-property" in rule_ids
    assert "css-undefined-custom-property" in rule_ids
    assert "css-missing-reduced-motion" in rule_ids


def test_audit_css_nested_scss_comments_strings_and_var_fallbacks(tmp_path: Path) -> None:
    (tmp_path / "card.scss").write_text(
        """
// .commented-out { color: #111 !important;
.card {
  background: #ffffff;
  color: var(--external-theme-fg, #111111);
  &::before {
    content: "{";
  }
  .title {
    font-weight: 600;
  }
}
""",
        encoding="utf-8",
    )
    res = audit_css.audit_css_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "css-id-selector" not in rule_ids, res["findings"]
    assert "css-unbalanced-braces" not in rule_ids, res["findings"]
    assert "css-undefined-custom-property" not in rule_ids, res["findings"]
    assert "css-high-specificity" not in rule_ids, res["findings"]


def test_audit_css_detects_unbalanced_braces(tmp_path: Path) -> None:
    (tmp_path / "broken.css").write_text(".box { color: red;\n", encoding="utf-8")
    res = audit_css.audit_css_project(tmp_path)
    assert any(f["rule_id"] == "css-unbalanced-braces" and f["severity"] == "critical" for f in res["findings"])


def test_audit_tokens_detects_color_drift_mixed_bps_overflow_and_touch_targets(tmp_path: Path) -> None:
    (tmp_path / "tokens.css").write_text(
        """
:root {
  --brand-primary: #0284c7;
}
.panel {
  color: #0385c8;
  width: 960px;
}
@media (min-width: 576px) { .a { display: block; } }
@media (min-width: 640px) { .b { display: block; } }
""",
        encoding="utf-8",
    )
    (tmp_path / "index.html").write_text(
        '<button class="w-4 h-4 bg-blue-600" aria-label="Close">x</button>\n',
        encoding="utf-8",
    )
    res = audit_tokens.audit_tokens_and_responsive(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "tokens-hardcoded-color-drift" in rule_ids
    assert "responsive-fixed-width-overflow" in rule_ids
    assert "responsive-mixed-breakpoint-scales" in rule_ids
    assert "responsive-tiny-touch-target" in rule_ids


def test_audit_tokens_dark_mode_parity_and_custom_touch_target_threshold(tmp_path: Path) -> None:
    (tmp_path / "ui.yaml").write_text("accessibility:\n  min_touch_target_px: 44\n", encoding="utf-8")
    (tmp_path / "theme.css").write_text(
        """
:root {
  --bg-surface: #ffffff;
  --text-primary: #0f172a;
}
.dark {
  --bg-surface: #0f172a;
}
""",
        encoding="utf-8",
    )
    (tmp_path / "App.tsx").write_text(
        """
export function App() {
  return (
    <div className="bg-white dark:bg-slate-900">
      <div className="bg-white text-slate-900">Missing dark pairs</div>
      <button className="w-8 h-8" aria-label="Icon">x</button>
    </div>
  );
}
""",
        encoding="utf-8",
    )
    res = audit_tokens.audit_tokens_and_responsive(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "tokens-dark-mode-missing-override" in rule_ids
    assert "--text-primary" in res["metrics"]["missing_dark_token_overrides"]
    assert "--bg-surface" not in res["metrics"]["missing_dark_token_overrides"]
    assert "tokens-tailwind-missing-dark-pair" in rule_ids
    # w-8 h-8 is 32px, which passes 24px default but fails configured min_touch_target_px: 44
    assert "responsive-tiny-touch-target" in rule_ids
