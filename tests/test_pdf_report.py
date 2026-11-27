"""Tests for ui_pdf_report.py printable HTML+SVG, stdlib/auto PDF generation & automated review."""

from __future__ import annotations

import json
from pathlib import Path

import generate_ui_report
import pytest
import ui_pdf_report


def _sample_report_data(count: int = 3) -> dict:
    findings = [
        {
            "rule_id": "a11y-low-color-contrast",
            "severity": "high",
            "category": "a11y",
            "source": "live" if i == 0 else "static",
            "file": f"src/Component{i}.tsx",
            "line": 10 + i,
            "message": f"Low contrast pair #{i} — check legibility & <script>alert(1)</script>",
            "remediation": "Use slate-700 on white for >= 4.5:1.",
            "contrast": {
                "valid": True,
                "fg_hex": "#94a3b8",
                "bg_hex": "#ffffff",
                "ratio": 2.54,
                "apca_lc": 35.1,
            },
        }
        for i in range(count)
    ]
    stack = {
        "frontend_frameworks": ["React", "Next.js"],
        "styling_engines": ["CSS", "PostCSS"],
        "ui_libraries": ["shadcn/ui"],
        "tailwind": {"detected": True, "major_version": 4, "prefix_value": None},
        "bootstrap": {"detected": False, "major_version": None},
        "framework_coexistence": {"tailwind_and_bootstrap": False, "collision_risk": False},
        "design_tokens": {"css_custom_property_count": 18, "dark_mode_detected": True},
    }
    health = generate_ui_report.compute_ui_health_score(findings, stack=stack)
    return {
        "tool": "antigravity-ui",
        "version": "1.0.0",
        "generated_at": "2026-11-27T23:00:00Z",
        "project_root": "/work/demo-<app>",
        "stack": stack,
        "health": health,
        "gate": {"passed": health["overall_score"] >= 80, "failures": []},
        "drift": {
            "baseline": {"label": "main"},
            "score_delta": 3.5,
            "has_regression": False,
            "counts": {"new": 0, "regressed": 0, "fixed": 2, "unchanged": 1},
        },
        "findings": findings,
    }


def test_printable_html_contains_svgs_swatches_drift_and_escapes_xss() -> None:
    html_out = ui_pdf_report.render_printable_html(_sample_report_data(2))
    assert "<svg" in html_out
    assert "Pillar Scorecard" in html_out
    assert "Drift vs main" in html_out
    assert "LIVE" in html_out
    assert "Lc 35.1" in html_out
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "demo-&lt;app&gt;" in html_out


def test_stdlib_pdf_multipage_generation_and_review_pass(tmp_path: Path) -> None:
    pdf_path = tmp_path / "deliverables" / "stdlib_report.pdf"
    res = ui_pdf_report.generate_pdf_report(_sample_report_data(35), pdf_path, engine="stdlib")
    assert res["engine"] == "stdlib"
    assert res["review"]["status"] == "PASS", res["review"]
    assert res["review"]["page_count"] >= 3
    assert res["review"]["file_size_kb"] > 1.0

    raw = pdf_path.read_bytes()
    assert raw.startswith(b"%PDF-1.4")
    assert b"%%EOF" in raw[-64:]


def test_auto_pdf_and_generate_ui_report_pdf_out_end_to_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "index.html").write_text(
        '<!DOCTYPE html><html><body><img src="a.png"><p class="text-slate-400 bg-white">Muted</p></body></html>\n',
        encoding="utf-8",
    )
    pdf_out = tmp_path / "deliverables" / "UI_AUDIT_REPORT.pdf"
    sarif_out = tmp_path / "deliverables" / "ui-report.sarif"
    html_out = tmp_path / "deliverables" / "UI_AUDIT_REPORT.html"

    rc = generate_ui_report.main(
        [
            "--scan",
            str(tmp_path),
            "--sarif-out",
            str(sarif_out),
            "--html-out",
            str(html_out),
            "--pdf-out",
            str(pdf_out),
            "--json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["pdf_out"] == str(pdf_out)
    assert payload["pdf_engine"] in {"chromium", "weasyprint", "stdlib"}
    assert payload["pdf_review"]["status"] == "PASS"
    assert payload["pdf_review"]["page_count"] >= 2
    assert pdf_out.is_file()
    assert pdf_out.read_bytes().startswith(b"%PDF-")

    # Standalone ui_pdf_report CLI smoke test
    standalone_pdf = tmp_path / "standalone.pdf"
    rc2 = ui_pdf_report.main(["--scan", str(tmp_path), "--pdf-out", str(standalone_pdf), "--json"])
    assert rc2 == 0
    payload2 = json.loads(capsys.readouterr().out)
    assert payload2["review"]["status"] == "PASS"
    assert standalone_pdf.is_file()


def test_review_pdf_detects_corrupted_file(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"not a pdf at all")
    rev = ui_pdf_report.review_pdf(bad_pdf)
    assert rev["status"] != "PASS"
    assert rev["issues"]
