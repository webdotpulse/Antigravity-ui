"""Tests for audit_a11y_contrast.py WCAG 2.2 + APCA contrast math, alpha, oklch & static scanner."""

from __future__ import annotations

from pathlib import Path

import audit_a11y_contrast


def test_exact_wcag_contrast_ratios_alpha_oklch_and_apca() -> None:
    bw = audit_a11y_contrast.evaluate_contrast("#000000", "#ffffff")
    assert bw["valid"] is True
    assert bw["ratio"] == 21.0
    assert bw["aaa_normal"] is True
    assert bw["apca_lc"] > 100.0
    assert bw["apca_body_pass"] is True

    aa_edge = audit_a11y_contrast.evaluate_contrast("#767676", "#ffffff")
    assert aa_edge["ratio"] >= 4.5
    assert aa_edge["aa_normal"] is True
    assert aa_edge["aaa_normal"] is False

    tw_low = audit_a11y_contrast.evaluate_contrast("text-slate-400", "bg-white")
    assert tw_low["valid"] is True
    assert tw_low["aa_normal"] is False

    bs_low = audit_a11y_contrast.evaluate_contrast("text-warning", "bg-light")
    assert bs_low["valid"] is True
    assert bs_low["aa_normal"] is False

    hsl_ok = audit_a11y_contrast.evaluate_contrast("hsl(0, 0%, 10%)", "rgb(255, 255, 255)")
    assert hsl_ok["valid"] is True
    assert hsl_ok["aaa_normal"] is True

    # Alpha compositing: rgba(0, 0, 0, 0.1) over white must fail AA (not falsely report 21:1)
    alpha_low = audit_a11y_contrast.evaluate_contrast("rgba(0, 0, 0, 0.1)", "#ffffff")
    assert alpha_low["valid"] is True
    assert alpha_low["ratio"] < 1.5
    assert alpha_low["aa_normal"] is False

    # Tailwind slash opacity modifier
    tw_alpha = audit_a11y_contrast.evaluate_contrast("text-black/15", "bg-white")
    assert tw_alpha["valid"] is True
    assert tw_alpha["aa_normal"] is False

    # CSS Color 4 oklch() and oklab()
    oklch_dark = audit_a11y_contrast.evaluate_contrast("oklch(0.2 0.02 250)", "oklch(0.98 0 0)")
    assert oklch_dark["valid"] is True
    assert oklch_dark["aa_normal"] is True

    oklab_pair = audit_a11y_contrast.evaluate_contrast("oklab(0.2 0 0)", "oklab(0.98 0 0)")
    assert oklab_pair["valid"] is True
    assert oklab_pair["aa_normal"] is True

    # Expanded Tailwind palette families (stone, lime, fuchsia)
    assert audit_a11y_contrast.parse_color("text-stone-900") is not None
    assert audit_a11y_contrast.parse_color("bg-fuchsia-500") is not None
    assert audit_a11y_contrast.parse_color("bg-lime-200") is not None


def test_a11y_static_scanner_detects_violations_dark_pairs_and_jsx(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(
        """
<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1, user-scalable=no">
</head>
<body>
  <h1>Title</h1>
  <h3>Skipped H2</h3>
  <img src="hero.png">
  <button class="text-gray-300 bg-white"></button>
  <div onclick="openMenu()">Menu</div>
  <input type="email" name="email">
  <a href="/next" tabindex="3">Next</a>
  <video src="promo.mp4" autoplay></video>
  <p class="text-lg text-slate-500 bg-slate-200">Not bold large text</p>
  <p class="dark:text-slate-600 dark:bg-slate-900">Low dark contrast</p>
</body>
</html>
""",
        encoding="utf-8",
    )
    (tmp_path / "Actions.tsx").write_text(
        """
export function Actions({ save }: { save: () => void }) {
  return <button onClick={() => save()} className="text-black/15 bg-white"></button>;
}
""",
        encoding="utf-8",
    )
    res = audit_a11y_contrast.audit_a11y_project(tmp_path)
    rule_ids = {f["rule_id"] for f in res["findings"]}
    assert "a11y-missing-html-lang" in rule_ids
    assert "a11y-missing-main-landmark" in rule_ids
    assert "a11y-viewport-zoom-disabled" in rule_ids
    assert "a11y-heading-level-skip" in rule_ids
    assert "a11y-img-missing-alt" in rule_ids
    assert "a11y-empty-interactive-control" in rule_ids
    assert "a11y-low-color-contrast" in rule_ids
    assert "a11y-clickable-non-interactive" in rule_ids
    assert "a11y-form-control-unlabeled" in rule_ids
    assert "a11y-positive-tabindex" in rule_ids
    assert "a11y-autoplay-unmuted" in rule_ids

    contrast_msgs = [f["message"] for f in res["findings"] if f["rule_id"] == "a11y-low-color-contrast"]
    assert any("dark:" in m and "dark:text-slate-600" in m for m in contrast_msgs)
    assert any("text-black/15" in m for m in contrast_msgs)
    assert any("text-slate-500" in m and "4.5:1" in m for m in contrast_msgs)
    # JSX empty button after arrow function must be detected
    assert any(f["rule_id"] == "a11y-empty-interactive-control" and f["file"] == "Actions.tsx" for f in res["findings"])
