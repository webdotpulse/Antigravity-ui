"""Tests for generate_ui_report.py scoring, caps, live merge, CI gates, SARIF, HTML & multiset ui_drift."""

from __future__ import annotations

import json
from pathlib import Path

import generate_ui_report
import ui_drift


def test_full_scan_sarif_html_live_merge_gate_and_xss_escaping(tmp_path: Path) -> None:
    (tmp_path / "ui.yaml").write_text(
        "thresholds:\n  min_health_score: 95\n  fail_on:\n    high: 1\n",
        encoding="utf-8",
    )
    (tmp_path / "index.html").write_text(
        '<!DOCTYPE html><html><body><img src="x.png"><p class="text-gray-300 bg-white">Low</p></body></html>\n',
        encoding="utf-8",
    )
    live_json = tmp_path / "live.json"
    live_json.write_text(
        json.dumps(
            [
                {
                    "url": "http://localhost:5173/",
                    "viewport": "375x812",
                    "theme": "dark",
                    "viewportWidth": 375,
                    "scrollWidth": 420,
                    "hasHorizontalOverflow": True,
                    "overflowNodes": [{"tag": "div", "cls": "hero-banner", "overflowPx": 45}],
                    "brokenImages": ["/missing.png"],
                    "smallTargets": [{"tag": "button", "text": "x", "w": 16, "h": 16}],
                    "clippedTextNodes": [{"tag": "span", "text": "Long Label", "clientWidth": 80, "scrollWidth": 140}],
                    "contrastSamples": [{"tag": "p", "text": "Muted", "fg": "rgb(148, 163, 184)", "bg": "rgb(255, 255, 255)"}],
                }
            ]
        ),
        encoding="utf-8",
    )
    sarif_out = tmp_path / "deliverables" / "ui-report.sarif"
    html_out = tmp_path / "deliverables" / "UI_AUDIT_REPORT.html"
    findings_out = tmp_path / "deliverables" / "ui-findings.json"

    # With --fail-on-gate, exit code must be 1 because high count >= 1 and score < 95
    rc = generate_ui_report.main(
        [
            "--scan",
            str(tmp_path),
            "--merge-live",
            str(live_json),
            "--findings-out",
            str(findings_out),
            "--sarif-out",
            str(sarif_out),
            "--html-out",
            str(html_out),
            "--fail-on-gate",
            "--json",
        ]
    )
    assert rc == 1
    sarif = json.loads(sarif_out.read_text(encoding="utf-8"))
    assert generate_ui_report.validate_sarif_dict(sarif) == []
    sarif_rule_ids = {r["ruleId"] for r in sarif["runs"][0]["results"]}
    assert "live-horizontal-overflow" in sarif_rule_ids
    assert "live-broken-image" in sarif_rule_ids
    assert "live-small-touch-target" in sarif_rule_ids
    assert "live-text-clipping" in sarif_rule_ids
    assert "live-low-computed-contrast" in sarif_rule_ids

    rendered_disk = html_out.read_text(encoding="utf-8")
    assert "LIVE" in rendered_disk
    assert "search-box" in rendered_disk
    assert "toggleTheme()" in rendered_disk
    assert "toggleGroupByFile()" in rendered_disk
    assert "data-cat-btn=" in rendered_disk

    # Verify HTML report escapes malicious payloads safely & renders drift banner
    injected = {
        "project_root": "/work/app-<script>alert(1)<script>",
        "version": "1.0.0",
        "generated_at": "2026-11-27T00:00:00Z",
        "drift": {
            "baseline": {"label": "main"},
            "score_delta": 4.5,
            "has_regression": False,
            "counts": {"new": 0, "regressed": 0, "fixed": 2, "unchanged": 1},
        },
        "findings": [
            {
                "rule_id": "xss-test",
                "severity": "high",
                "category": "style",
                "file": "a<script>.css",
                "line": 1,
                "message": "<img src=x onerror=alert(1)>",
                "remediation": "Escape safely",
            }
        ],
    }
    rendered = generate_ui_report.render_html_report(injected)
    assert "<script>alert(1)" not in rendered
    assert "app-&lt;script&gt;alert(1)&lt;script&gt;" in rendered
    assert "a&lt;script&gt;.css" in rendered
    assert "&lt;img src=x onerror=alert(1)&gt;" in rendered
    assert "Drift vs main" in rendered


def test_per_rule_penalty_saturation_cap_prevents_zero_cliff() -> None:
    # 50 repeated low findings of the same rule should cap at -6.0 (pillar score 94.0, not 50.0)
    noisy = [
        {"rule_id": "tw-duplicate-class", "severity": "low", "category": "tailwind", "file": f"f{i}.tsx", "line": 1, "message": "dup"}
        for i in range(50)
    ]
    score = generate_ui_report.compute_ui_health_score(noisy)
    assert score["pillars"]["tailwind"]["score"] == 94.0


def test_ui_drift_multiset_tracks_duplicate_regressions_and_history(tmp_path: Path) -> None:
    db_path = tmp_path / ".ui-drift" / "baselines.db"
    f1 = [
        {"rule_id": "a11y-img-missing-alt", "severity": "high", "category": "a11y", "file": "index.html", "line": 10, "message": "<img> element is missing an 'alt' attribute."}
    ]
    h1 = generate_ui_report.compute_ui_health_score(f1)
    saved = ui_drift.save_baseline(db_path, "main", f1, h1)
    assert saved["snapshot_id"] == 1

    # Add two more identical missing-alt findings in the SAME file + a Tailwind regression
    f2 = f1 + [
        {"rule_id": "a11y-img-missing-alt", "severity": "high", "category": "a11y", "file": "index.html", "line": 22, "message": "<img> element is missing an 'alt' attribute."},
        {"rule_id": "a11y-img-missing-alt", "severity": "high", "category": "a11y", "file": "index.html", "line": 35, "message": "<img> element is missing an 'alt' attribute."},
        {"rule_id": "tw-conflicting-classes", "severity": "high", "category": "tailwind", "file": "b.tsx", "line": 9, "message": "p-4 p-6"},
    ]
    h2 = generate_ui_report.compute_ui_health_score(f2)
    diff = ui_drift.compare_against_baseline(db_path, f2, h2, baseline_label="main")
    assert diff["has_regression"] is True
    assert diff["counts"]["new"] == 3
    assert diff["counts"]["unchanged"] == 1
    assert diff["score_delta"] < 0

    hist = ui_drift.list_history(db_path)
    assert len(hist) == 1
    assert hist[0]["label"] == "main"
