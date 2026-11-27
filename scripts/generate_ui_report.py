#!/usr/bin/env python3
"""Deterministic 0-100 UI Health Scorer, live-DOM merger, OASIS SARIF v2.1.0 & HTML dashboard."""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from audit_a11y_contrast import audit_a11y_project, evaluate_contrast
from audit_bootstrap import audit_bootstrap_project
from audit_components import audit_components_project
from audit_css import audit_css_project
from audit_tailwind import audit_tailwind_project
from audit_tokens import audit_tokens_and_responsive
from detect_ui_stack import detect_ui_stack
from runtime import filter_findings, load_plugin_version, load_ui_config
from ui_pdf_report import generate_pdf_report

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_VERSION = "2.1.0"

SEVERITY_PENALTY: dict[str, float] = {
    "critical": 18.0,
    "high": 8.0,
    "medium": 3.5,
    "low": 1.0,
    "info": 0.0,
}

# Per-rule cumulative penalty caps within a pillar so one noisy rule cannot zero out large repos
MAX_RULE_PENALTY: dict[str, float] = {
    "critical": 36.0,
    "high": 24.0,
    "medium": 14.0,
    "low": 6.0,
    "info": 0.0,
}

SEVERITY_TO_SARIF_LEVEL: dict[str, str] = {
    "critical": "error",
    "high": "error",
    "medium": "warning",
    "low": "note",
    "info": "note",
}

PILLAR_WEIGHTS: dict[str, float] = {
    "style": 0.20,
    "tailwind": 0.15,
    "bootstrap": 0.15,
    "a11y": 0.25,
    "responsive": 0.15,
    "tokens": 0.10,
}


def grade_for_score(score: float) -> str:
    if score >= 95:
        return "A+"
    if score >= 90:
        return "A"
    if score >= 85:
        return "A-"
    if score >= 80:
        return "B+"
    if score >= 75:
        return "B"
    if score >= 70:
        return "B-"
    if score >= 60:
        return "C"
    if score >= 50:
        return "D"
    return "F"


def compute_ui_health_score(findings: list[dict[str, Any]], stack: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compute weighted 0-100 UI Health Score across applicable pillars with per-rule saturation caps."""
    active_weights = dict(PILLAR_WEIGHTS)
    if stack:
        if not stack.get("tailwind", {}).get("detected"):
            active_weights.pop("tailwind", None)
        if not stack.get("bootstrap", {}).get("detected"):
            active_weights.pop("bootstrap", None)

    weight_sum = sum(active_weights.values()) or 1.0
    # Track per-(pillar, rule_id) penalty so each rule saturates at MAX_RULE_PENALTY[severity]
    pillar_rule_penalties: dict[str, dict[str, float]] = {k: defaultdict(float) for k in active_weights}
    pillar_counts: dict[str, int] = {k: 0 for k in active_weights}

    for f in findings:
        cat = str(f.get("category", "style")).lower()
        if cat not in pillar_rule_penalties:
            cat = "style"
        sev = str(f.get("severity", "low")).lower()
        rid = str(f.get("rule_id") or "ui-finding")
        step = SEVERITY_PENALTY.get(sev, 1.0)
        cap = MAX_RULE_PENALTY.get(sev, 6.0)
        current_rule_pen = pillar_rule_penalties[cat][rid]
        pillar_rule_penalties[cat][rid] = min(cap, current_rule_pen + step) if cap > 0 else current_rule_pen
        pillar_counts[cat] += 1

    pillar_scores: dict[str, dict[str, Any]] = {}
    weighted_total = 0.0
    for pillar, weight in active_weights.items():
        total_pen = sum(pillar_rule_penalties[pillar].values())
        score = max(0.0, round(100.0 - total_pen, 1))
        norm_weight = weight / weight_sum
        weighted_total += score * norm_weight
        pillar_scores[pillar] = {
            "score": score,
            "grade": grade_for_score(score),
            "weight": round(norm_weight, 4),
            "findings": pillar_counts[pillar],
        }

    overall = round(weighted_total, 1)
    return {
        "overall_score": overall,
        "grade": grade_for_score(overall),
        "pillars": pillar_scores,
        "severity_counts": dict(Counter(str(f.get("severity", "low")).lower() for f in findings)),
        "total_findings": len(findings),
    }


def evaluate_quality_gate(health: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """Evaluate configured ``ui.yaml`` CI quality gates (``min_health_score`` and ``fail_on``)."""
    thresholds = cfg.get("thresholds") if isinstance(cfg.get("thresholds"), dict) else {}
    min_score = float(thresholds.get("min_health_score", 80))
    fail_on = thresholds.get("fail_on") if isinstance(thresholds.get("fail_on"), dict) else {}
    sev_counts = health.get("severity_counts") or {}

    failures: list[str] = []
    if float(health.get("overall_score", 0.0)) < min_score:
        failures.append(
            f"UI Health Score {health['overall_score']} is below min_health_score threshold ({min_score})."
        )
    for sev, limit in fail_on.items():
        if isinstance(limit, (int, float)) and not isinstance(limit, bool) and limit > 0:
            actual = int(sev_counts.get(str(sev).lower(), 0))
            if actual >= int(limit):
                failures.append(
                    f"Severity '{sev}' count ({actual}) reached/exceeded fail_on limit ({int(limit)})."
                )
    return {
        "passed": len(failures) == 0,
        "min_health_score": min_score,
        "fail_on": fail_on,
        "failures": failures,
    }


def normalize_live_findings(raw_live: Any, wcag_level: str = "AA") -> list[dict[str, Any]]:
    """Convert Chrome DevTools MCP live capture JSON (single or list of snapshots) to canonical findings."""
    snapshots: list[dict[str, Any]] = []
    if isinstance(raw_live, list):
        snapshots = [x for x in raw_live if isinstance(x, dict)]
    elif isinstance(raw_live, dict):
        if isinstance(raw_live.get("snapshots"), list):
            snapshots = [x for x in raw_live["snapshots"] if isinstance(x, dict)]
        else:
            snapshots = [raw_live]

    out: list[dict[str, Any]] = []
    for snap in snapshots:
        # Pass through pre-formatted findings
        if isinstance(snap.get("findings"), list):
            for item in snap["findings"]:
                if isinstance(item, dict) and item.get("rule_id") and item.get("message"):
                    merged = dict(item)
                    merged.setdefault("source", "live")
                    merged.setdefault("file", snap.get("url") or "live-dom")
                    merged.setdefault("line", 1)
                    out.append(merged)

        url = str(snap.get("url") or "live-dom")
        vp = str(snap.get("viewport") or f"{snap.get('viewportWidth', '?')}px")
        theme = str(snap.get("theme") or "light")
        ctx = f"{vp} {theme}"

        if snap.get("hasHorizontalOverflow"):
            nodes = snap.get("overflowNodes") or []
            sample = ", ".join(
                f"<{n.get('tag', '?')}.{str(n.get('cls', ''))[:30]}> (+{n.get('overflowPx', '?')}px)"
                for n in nodes[:3]
                if isinstance(n, dict)
            )
            out.append(
                {
                    "rule_id": "live-horizontal-overflow",
                    "severity": "high",
                    "category": "responsive",
                    "source": "live",
                    "viewport": vp,
                    "theme": theme,
                    "file": url,
                    "line": 1,
                    "message": (
                        f"Rendered horizontal overflow at {ctx} "
                        f"(scrollWidth {snap.get('scrollWidth')} > clientWidth {snap.get('viewportWidth')})"
                        + (f": {sample}" if sample else ".")
                    ),
                    "remediation": "Constrain overflowing elements with max-width: 100%, min-w-0, or responsive wrappers.",
                }
            )

        for img_src in snap.get("brokenImages") or []:
            out.append(
                {
                    "rule_id": "live-broken-image",
                    "severity": "high",
                    "category": "style",
                    "source": "live",
                    "viewport": vp,
                    "theme": theme,
                    "file": url,
                    "line": 1,
                    "message": f"Broken rendered <img> at {ctx}: '{str(img_src)[:80]}' (naturalWidth === 0).",
                    "remediation": "Verify image asset path, CDN CORS headers, and fallback handling.",
                }
            )

        for tgt in snap.get("smallTargets") or []:
            if not isinstance(tgt, dict):
                continue
            out.append(
                {
                    "rule_id": "live-small-touch-target",
                    "severity": "medium",
                    "category": "responsive",
                    "source": "live",
                    "viewport": vp,
                    "theme": theme,
                    "file": url,
                    "line": 1,
                    "message": (
                        f"Rendered <{tgt.get('tag', 'control')}> '{str(tgt.get('text', ''))[:30]}' is "
                        f"{tgt.get('w')}x{tgt.get('h')}px at {ctx} (< 24x24px WCAG 2.2 minimum)."
                    ),
                    "remediation": "Increase interactive hit area to at least 24x24px (44x44px recommended on mobile).",
                }
            )

        for clip in snap.get("clippedTextNodes") or []:
            if not isinstance(clip, dict):
                continue
            out.append(
                {
                    "rule_id": "live-text-clipping",
                    "severity": "medium",
                    "category": "responsive",
                    "source": "live",
                    "viewport": vp,
                    "theme": theme,
                    "file": url,
                    "line": 1,
                    "message": (
                        f"Clipped text in <{clip.get('tag', '?')}> '{str(clip.get('text', ''))[:40]}' at {ctx} "
                        f"(scrollWidth {clip.get('scrollWidth')} > clientWidth {clip.get('clientWidth')})."
                    ),
                    "remediation": "Allow wrapping, add min-w-0 in flex layouts, or expose full text via tooltip/disclosure.",
                }
            )

        for sample in snap.get("contrastSamples") or snap.get("contrastFailures") or []:
            if not isinstance(sample, dict) or not sample.get("fg") or not sample.get("bg"):
                continue
            res = evaluate_contrast(str(sample["fg"]), str(sample["bg"]))
            if not res.get("valid"):
                continue
            is_large = bool(sample.get("isLarge"))
            min_req = (4.5 if is_large else 7.0) if wcag_level == "AAA" else (3.0 if is_large else 4.5)
            if res["ratio"] < min_req:
                out.append(
                    {
                        "rule_id": "live-low-computed-contrast",
                        "severity": "high" if res["ratio"] < 3.0 else "medium",
                        "category": "a11y",
                        "source": "live",
                        "viewport": vp,
                        "theme": theme,
                        "file": url,
                        "line": 1,
                        "message": (
                            f"Computed contrast {res['ratio']}:1 (APCA Lc {res['apca_lc']}) at {ctx} on "
                            f"<{sample.get('tag', 'text')}> '{str(sample.get('text', ''))[:30]}' "
                            f"({res['fg_hex']} on {res['bg_hex']}, min {min_req}:1)."
                        ),
                        "remediation": f"Adjust computed text or surface token in {theme} mode to meet >= {min_req}:1.",
                        "contrast": res,
                    }
                )

    return out


def _deduplicate_and_sort(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    combined: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, int, str]] = set()
    for item in findings:
        key = (
            str(item.get("rule_id", "")),
            str(item.get("file", "")),
            int(item.get("line", 1)),
            str(item.get("message", "")),
        )
        if key not in seen_keys:
            seen_keys.add(key)
            combined.append(item)

    sev_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    combined.sort(
        key=lambda x: (
            sev_rank.get(str(x.get("severity", "low")).lower(), 5),
            str(x.get("file", "")),
            int(x.get("line", 0)),
        )
    )
    return combined


def run_full_static_scan(project_root: Path) -> dict[str, Any]:
    """Run all deterministic UI/CSS/Tailwind/Bootstrap/a11y/token/component scanners in a single stack pass."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    stack = detect_ui_stack(root)
    css_res = audit_css_project(root)
    tw_res = audit_tailwind_project(root, stack=stack) if stack["tailwind"]["detected"] else {"findings": [], "total_findings": 0}
    bs_res = audit_bootstrap_project(root, stack=stack) if stack["bootstrap"]["detected"] else {"findings": [], "total_findings": 0}
    a11y_res = audit_a11y_project(root)
    tok_res = audit_tokens_and_responsive(root)
    comp_res = audit_components_project(root, stack=stack)

    all_raw = [
        *css_res["findings"],
        *tw_res["findings"],
        *bs_res["findings"],
        *a11y_res["findings"],
        *tok_res["findings"],
        *comp_res["findings"],
    ]
    combined = _deduplicate_and_sort(filter_findings(all_raw, root, cfg))
    score_summary = compute_ui_health_score(combined, stack=stack)
    gate = evaluate_quality_gate(score_summary, cfg)
    return {
        "tool": "antigravity-ui",
        "version": load_plugin_version(),
        "generated_at": datetime.now(UTC).isoformat(),
        "project_root": str(root),
        "stack": stack,
        "health": score_summary,
        "gate": gate,
        "findings": combined,
    }


def build_sarif(findings: list[dict[str, Any]], version: str | None = None) -> dict[str, Any]:
    """Convert UI findings into an OASIS SARIF v2.1.0 compliant envelope."""
    ver = version or load_plugin_version()
    rules_by_id: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []

    for f in findings:
        rule_id = str(f.get("rule_id") or "ui-finding")
        severity = str(f.get("severity") or "medium").lower()
        category = str(f.get("category") or "style").lower()
        source = str(f.get("source") or "static")
        message = str(f.get("message") or "UI quality issue detected.")
        remediation = str(f.get("remediation") or "")
        file_uri = str(f.get("file") or "unknown").replace("\\", "/")
        line_no = max(1, int(f.get("line") or 1))

        if rule_id not in rules_by_id:
            rules_by_id[rule_id] = {
                "id": rule_id,
                "name": rule_id,
                "shortDescription": {"text": f"[{category}] {rule_id}"},
                "fullDescription": {"text": remediation or message},
                "defaultConfiguration": {"level": SEVERITY_TO_SARIF_LEVEL.get(severity, "warning")},
                "properties": {"category": category, "tags": ["ui", category]},
            }

        results.append(
            {
                "ruleId": rule_id,
                "level": SEVERITY_TO_SARIF_LEVEL.get(severity, "warning"),
                "message": {"text": f"{message}" + (f" Remediation: {remediation}" if remediation else "")},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": file_uri},
                            "region": {"startLine": line_no},
                        }
                    }
                ],
                "properties": {"severity": severity, "category": category, "source": source},
            }
        )

    return {
        "$schema": SARIF_SCHEMA,
        "version": SARIF_VERSION,
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Antigravity UI",
                        "version": ver,
                        "informationUri": "https://github.com/webdotpulse/Antigravity-ui",
                        "rules": list(rules_by_id.values()),
                    }
                },
                "results": results,
            }
        ],
    }


def validate_sarif_dict(payload: Any) -> list[str]:
    """Validate minimal OASIS SARIF v2.1.0 structural invariants."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["SARIF root must be a JSON object"]
    if payload.get("version") != "2.1.0":
        errors.append(f"SARIF version must be '2.1.0', got {payload.get('version')!r}")
    runs = payload.get("runs")
    if not isinstance(runs, list) or not runs:
        errors.append("SARIF 'runs' must be a non-empty list")
        return errors
    for idx, run in enumerate(runs):
        if not isinstance(run, dict):
            errors.append(f"runs[{idx}] must be an object")
            continue
        driver = (run.get("tool") or {}).get("driver") if isinstance(run.get("tool"), dict) else None
        if not isinstance(driver, dict) or not driver.get("name"):
            errors.append(f"runs[{idx}].tool.driver.name is required")
        results = run.get("results")
        if not isinstance(results, list):
            errors.append(f"runs[{idx}].results must be a list")
            continue
        for r_idx, res in enumerate(results):
            if not isinstance(res, dict):
                errors.append(f"runs[{idx}].results[{r_idx}] must be an object")
                continue
            if not res.get("ruleId"):
                errors.append(f"runs[{idx}].results[{r_idx}].ruleId is required")
            msg = res.get("message")
            if not isinstance(msg, dict) or not msg.get("text"):
                errors.append(f"runs[{idx}].results[{r_idx}].message.text is required")
    return errors


def render_html_report(report_data: dict[str, Any]) -> str:
    """Render a self-contained, XSS-safe interactive HTML UI audit dashboard."""
    health = report_data.get("health") or compute_ui_health_score(report_data.get("findings", []))
    findings = report_data.get("findings", [])
    stack = report_data.get("stack") or {}
    drift = report_data.get("drift") if isinstance(report_data.get("drift"), dict) else None
    project_name = html.escape(Path(str(report_data.get("project_root", "."))).name or "project")
    generated_at = html.escape(str(report_data.get("generated_at", "")))
    version = html.escape(str(report_data.get("version", load_plugin_version())))
    score = health["overall_score"]
    grade = html.escape(str(health["grade"]))
    sev_counts = Counter(str(f.get("severity", "low")).lower() for f in findings)
    cat_counts = Counter(str(f.get("category", "style")).lower() for f in findings)
    live_count = sum(1 for f in findings if f.get("source") == "live")

    pillar_cards: list[str] = []
    pillar_filter_btns: list[str] = [
        f'<button type="button" class="active" data-cat-btn="all" onclick="setCat(\'all\', this)">All Pillars ({len(findings)})</button>'
    ]
    for name, info in health.get("pillars", {}).items():
        p_score = info["score"]
        p_grade = html.escape(str(info["grade"]))
        p_cnt = int(info["findings"])
        esc_name = html.escape(name)
        bar_color = "#10b981" if p_score >= 85 else ("#f59e0b" if p_score >= 65 else "#ef4444")
        pillar_cards.append(
            f'<div class="pillar-card">'
            f'<div class="pillar-head"><span>{html.escape(name.title())}</span>'
            f'<span class="badge">{p_grade} ({p_score})</span></div>'
            f'<div class="bar"><div class="bar-fill" style="width:{min(100, max(0, p_score))}%;background:{bar_color};"></div></div>'
            f'<div class="pillar-meta">{p_cnt} finding(s)</div></div>'
        )
        pillar_filter_btns.append(
            f'<button type="button" data-cat-btn="{esc_name}" onclick="setCat(\'{esc_name}\', this)">'
            f'{html.escape(name.title())} ({cat_counts.get(name, 0)})</button>'
        )

    drift_banner = ""
    if drift and "score_delta" in drift and "counts" in drift:
        delta = float(drift["score_delta"])
        sign = "+" if delta > 0 else ""
        base_lbl = html.escape(str((drift.get("baseline") or {}).get("label", "baseline")))
        c = drift["counts"]
        tone = "drift-good" if not drift.get("has_regression") else "drift-warn"
        drift_banner = (
            f'<div class="drift-banner {tone}" role="status">'
            f'<strong>Drift vs {base_lbl}:</strong> {sign}{delta:.1f} pts &bull; '
            f'new: {int(c.get("new", 0))}, regressed: {int(c.get("regressed", 0))}, '
            f'fixed: {int(c.get("fixed", 0))}, unchanged: {int(c.get("unchanged", 0))}'
            f"</div>"
        )

    rows: list[str] = []
    for f in findings:
        sev = html.escape(str(f.get("severity", "low")).lower())
        cat = html.escape(str(f.get("category", "style")).lower())
        rid = html.escape(str(f.get("rule_id", "")))
        file_only = html.escape(str(f.get("file", "")))
        loc = html.escape(f"{f.get('file', '')}:{f.get('line', 1)}")
        msg = html.escape(str(f.get("message", "")))
        rem = html.escape(str(f.get("remediation", "")))
        src_badge = '<span class="live-pill">LIVE</span> ' if f.get("source") == "live" else ""
        swatch = ""
        contrast = f.get("contrast")
        if isinstance(contrast, dict) and contrast.get("valid"):
            fg_h = html.escape(str(contrast.get("fg_hex", "#000000")))
            bg_h = html.escape(str(contrast.get("bg_hex", "#ffffff")))
            lc_str = f" | Lc {contrast['apca_lc']}" if "apca_lc" in contrast else ""
            swatch = f'<span class="swatch" style="color:{fg_h};background:{bg_h};">Aa {contrast.get("ratio")}:1{html.escape(lc_str)}</span>'
        search_blob = html.escape(f"{f.get('rule_id', '')} {f.get('file', '')} {f.get('message', '')}".lower())
        rows.append(
            f'<tr data-sev="{sev}" data-cat="{cat}" data-file="{file_only}" data-search="{search_blob}">'
            f'<td><span class="sev sev-{sev}">{sev.upper()}</span></td>'
            f'<td><span class="cat">{cat}</span></td>'
            f'<td>{src_badge}<code>{rid}</code></td>'
            f'<td><code>{loc}</code></td>'
            f'<td>{msg} {swatch}<div class="rem">{rem}</div></td>'
            f"</tr>"
        )

    tw_badge = f"Tailwind v{stack.get('tailwind', {}).get('major_version')}" if stack.get("tailwind", {}).get("detected") else "No Tailwind"
    bs_badge = f"Bootstrap v{stack.get('bootstrap', {}).get('major_version')}" if stack.get("bootstrap", {}).get("detected") else "No Bootstrap"
    live_meta = f" &bull; {live_count} live finding(s)" if live_count else ""

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Antigravity UI Audit Report - {project_name}</title>
<style>
  :root {{ --bg:#0f172a; --card:#1e293b; --text:#f8fafc; --muted:#94a3b8; --border:#334155; --accent:#38bdf8; }}
  html[data-theme="light"] {{ --bg:#f8fafc; --card:#ffffff; --text:#0f172a; --muted:#475569; --border:#e2e8f0; --accent:#0284c7; }}
  @media (prefers-color-scheme: light) {{
    html:not([data-theme="dark"]) {{ --bg:#f8fafc; --card:#ffffff; --text:#0f172a; --muted:#475569; --border:#e2e8f0; --accent:#0284c7; }}
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); line-height:1.5; }}
  main {{ max-width:1240px; margin:0 auto; padding:2rem 1.25rem; }}
  header {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:1rem; margin-bottom:1.5rem; }}
  .header-right {{ display:flex; align-items:center; gap:.75rem; }}
  .score-box {{ background:var(--card); border:1px solid var(--border); border-radius:16px; padding:1rem 1.5rem; text-align:center; min-width:155px; }}
  .score-val {{ font-size:2.4rem; font-weight:800; color:var(--accent); line-height:1.1; }}
  .drift-banner {{ padding:.75rem 1rem; border-radius:10px; border:1px solid var(--border); margin-bottom:1.25rem; font-size:.9rem; }}
  .drift-good {{ background:rgba(16,185,129,.12); border-color:#10b981; }}
  .drift-warn {{ background:rgba(239,68,68,.12); border-color:#ef4444; }}
  .pillars {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:1rem; margin-bottom:1.5rem; }}
  .pillar-card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:1rem; }}
  .pillar-head {{ display:flex; justify-content:space-between; font-weight:600; margin-bottom:.5rem; }}
  .bar {{ height:8px; background:var(--border); border-radius:99px; overflow:hidden; }}
  .bar-fill {{ height:100%; border-radius:99px; }}
  .pillar-meta {{ font-size:.85rem; color:var(--muted); margin-top:.4rem; }}
  .toolbar {{ display:flex; flex-direction:column; gap:.65rem; margin-bottom:1rem; }}
  .toolbar-row {{ display:flex; flex-wrap:wrap; align-items:center; gap:.5rem; justify-content:space-between; }}
  .filters {{ display:flex; flex-wrap:wrap; gap:.4rem; }}
  button {{ background:var(--card); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:.4rem .75rem; cursor:pointer; font-size:.85rem; }}
  button:focus-visible, input:focus-visible {{ outline:2px solid var(--accent); outline-offset:2px; }}
  button.active {{ border-color:var(--accent); color:var(--accent); font-weight:600; }}
  .search-input {{ background:var(--card); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:.45rem .75rem; min-width:240px; font-size:.88rem; }}
  .table-wrap {{ overflow-x:auto; background:var(--card); border:1px solid var(--border); border-radius:12px; }}
  table {{ width:100%; border-collapse:collapse; font-size:.92rem; }}
  th, td {{ text-align:left; padding:.75rem 1rem; border-bottom:1px solid var(--border); vertical-align:top; }}
  th {{ font-size:.78rem; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); }}
  tr.file-group-row td {{ background:rgba(56,189,248,.08); font-weight:700; font-size:.86rem; color:var(--accent); }}
  .sev {{ display:inline-block; padding:.15rem .5rem; border-radius:6px; font-size:.75rem; font-weight:700; }}
  .sev-critical {{ background:#7f1d1d; color:#fecaca; }}
  .sev-high {{ background:#9a3412; color:#fed7aa; }}
  .sev-medium {{ background:#854d0e; color:#fef08a; }}
  .sev-low {{ background:#1e3a8a; color:#bfdbfe; }}
  .sev-info {{ background:#334155; color:#e2e8f0; }}
  .live-pill {{ display:inline-block; padding:.1rem .4rem; border-radius:4px; background:#0e7490; color:#ecfeff; font-size:.7rem; font-weight:700; vertical-align:middle; }}
  .cat {{ font-size:.8rem; color:var(--muted); text-transform:uppercase; }}
  .rem {{ font-size:.82rem; color:var(--muted); margin-top:.25rem; }}
  .swatch {{ display:inline-block; padding:.1rem .45rem; border-radius:4px; border:1px solid var(--border); font-size:.78rem; font-weight:600; margin-left:.35rem; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:.84em; }}
</style>
</head>
<body>
<main>
  <header>
    <div>
      <h1>Antigravity UI Audit &mdash; {project_name}</h1>
      <p style="color:var(--muted);margin:.25rem 0 0;">v{version} &bull; {html.escape(tw_badge)} &bull; {html.escape(bs_badge)}{live_meta} &bull; {generated_at}</p>
    </div>
    <div class="header-right">
      <button type="button" id="theme-toggle" onclick="toggleTheme()">Toggle Theme</button>
      <div class="score-box">
        <div class="score-val">{score}</div>
        <div>Grade <strong>{grade}</strong> &bull; {len(findings)} finding(s)</div>
      </div>
    </div>
  </header>
  {drift_banner}
  <section class="pillars" aria-label="Category scores">
    {"".join(pillar_cards)}
  </section>
  <section aria-label="Findings">
    <div class="toolbar">
      <div class="toolbar-row">
        <div class="filters" role="group" aria-label="Filter by severity">
          <button type="button" class="active" data-sev-btn="all" onclick="setSev('all', this)">All ({len(findings)})</button>
          <button type="button" data-sev-btn="critical" onclick="setSev('critical', this)">Critical ({sev_counts.get('critical', 0)})</button>
          <button type="button" data-sev-btn="high" onclick="setSev('high', this)">High ({sev_counts.get('high', 0)})</button>
          <button type="button" data-sev-btn="medium" onclick="setSev('medium', this)">Medium ({sev_counts.get('medium', 0)})</button>
          <button type="button" data-sev-btn="low" onclick="setSev('low', this)">Low ({sev_counts.get('low', 0)})</button>
          <button type="button" data-sev-btn="info" onclick="setSev('info', this)">Info ({sev_counts.get('info', 0)})</button>
        </div>
        <div class="filters">
          <input type="search" id="search-box" class="search-input" placeholder="Search file, rule, or message..." oninput="applyFilters()" aria-label="Search findings" />
          <button type="button" id="group-toggle" onclick="toggleGroupByFile()">Group by File</button>
        </div>
      </div>
      <div class="filters" role="group" aria-label="Filter by pillar">
        {"".join(pillar_filter_btns)}
      </div>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th>Severity</th><th>Pillar</th><th>Rule</th><th>Location</th><th>Details &amp; Remediation</th></tr></thead>
        <tbody id="findings-body">{"".join(rows) or '<tr><td colspan="5">No UI findings detected.</td></tr>'}</tbody>
      </table>
    </div>
  </section>
</main>
<script>
let activeSev = 'all';
let activeCat = 'all';
let groupedByFile = false;
const tbody = document.getElementById('findings-body');
const originalRows = Array.from(tbody.querySelectorAll('tr[data-sev]'));

function setSev(sev, btn) {{
  activeSev = sev;
  document.querySelectorAll('[data-sev-btn]').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  applyFilters();
}}
function setCat(cat, btn) {{
  activeCat = cat;
  document.querySelectorAll('[data-cat-btn]').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  applyFilters();
}}
function toggleTheme() {{
  const root = document.documentElement;
  root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
}}
function toggleGroupByFile() {{
  groupedByFile = !groupedByFile;
  document.getElementById('group-toggle').classList.toggle('active', groupedByFile);
  applyFilters();
}}
function applyFilters() {{
  const q = (document.getElementById('search-box').value || '').trim().toLowerCase();
  const visible = originalRows.filter(tr => {{
    const okSev = activeSev === 'all' || tr.dataset.sev === activeSev;
    const okCat = activeCat === 'all' || tr.dataset.cat === activeCat;
    const okQ = !q || (tr.dataset.search || '').includes(q);
    return okSev && okCat && okQ;
  }});
  tbody.innerHTML = '';
  if (!visible.length) {{
    tbody.innerHTML = '<tr><td colspan="5">No matching UI findings.</td></tr>';
    return;
  }}
  if (!groupedByFile) {{
    visible.forEach(tr => tbody.appendChild(tr));
    return;
  }}
  const groups = new Map();
  visible.forEach(tr => {{
    const f = tr.dataset.file || 'unknown';
    if (!groups.has(f)) groups.set(f, []);
    groups.get(f).push(tr);
  }});
  for (const [file, list] of groups.entries()) {{
    const hdr = document.createElement('tr');
    hdr.className = 'file-group-row';
    const td = document.createElement('td');
    td.colSpan = 5;
    td.textContent = file + ' (' + list.length + ')';
    hdr.appendChild(td);
    tbody.appendChild(hdr);
    list.forEach(tr => tbody.appendChild(tr));
  }}
}}
</script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score UI health, merge live findings, and generate SARIF v2.1.0 + HTML reports.")
    parser.add_argument("--scan", help="Run all static UI scanners against this project directory.")
    parser.add_argument("--input", help="Path to existing ui-findings.json file.")
    parser.add_argument("--merge-live", help="Optional path to Chrome DevTools / live DOM verification JSON to merge.")
    parser.add_argument("--drift-json", help="Optional path to ui_drift.py compare JSON to display in HTML report.")
    parser.add_argument("--findings-out", help="Optional path to write aggregated ui-findings.json.")
    parser.add_argument("--sarif-out", help="Path to write OASIS SARIF v2.1.0 file.")
    parser.add_argument("--html-out", help="Path to write standalone HTML dashboard report.")
    parser.add_argument("--pdf-out", help="Path to write executive A4 PDF report (e.g. deliverables/UI_AUDIT_REPORT.pdf).")
    parser.add_argument(
        "--pdf-engine",
        choices=["auto", "chromium", "weasyprint", "stdlib"],
        default="auto",
        help="PDF rendering engine when --pdf-out is requested (default: auto).",
    )
    parser.add_argument("--use-config-outputs", action="store_true", help="Write default artifacts per ui.yaml reporting.* settings.")
    parser.add_argument("--fail-on-gate", action="store_true", help="Exit 1 if ui.yaml min_health_score or fail_on thresholds fail.")
    parser.add_argument("--json", action="store_true", help="Output summary JSON to stdout.")
    args = parser.parse_args(argv)

    target_root = Path(args.scan or ".").resolve()
    cfg = load_ui_config(target_root)

    if args.scan:
        report_data = run_full_static_scan(target_root)
    elif args.input:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        findings = raw.get("findings", []) if isinstance(raw, dict) else raw
        proj_root = Path(raw.get("project_root", ".")) if isinstance(raw, dict) else Path(".")
        cfg = load_ui_config(proj_root)
        stack_obj = raw.get("stack", {}) if isinstance(raw, dict) else {}
        report_data = {
            "tool": "antigravity-ui",
            "version": load_plugin_version(),
            "generated_at": datetime.now(UTC).isoformat(),
            "project_root": str(proj_root),
            "stack": stack_obj,
            "health": compute_ui_health_score(findings, stack=stack_obj or None),
            "findings": findings,
        }
    else:
        report_data = run_full_static_scan(target_root)

    # Merge optional live browser verification findings
    if args.merge_live:
        raw_live = json.loads(Path(args.merge_live).read_text(encoding="utf-8"))
        wcag_level = str(cfg.get("accessibility", {}).get("wcag_level", "AA")).upper()
        live_items = normalize_live_findings(raw_live, wcag_level=wcag_level)
        merged_findings = _deduplicate_and_sort([*report_data["findings"], *live_items])
        report_data["findings"] = merged_findings
        report_data["health"] = compute_ui_health_score(merged_findings, stack=report_data.get("stack") or None)

    if args.drift_json:
        report_data["drift"] = json.loads(Path(args.drift_json).read_text(encoding="utf-8"))

    gate = evaluate_quality_gate(report_data["health"], cfg)
    report_data["gate"] = gate

    sarif = build_sarif(report_data["findings"], version=report_data["version"])
    sarif_errors = validate_sarif_dict(sarif)
    if sarif_errors:
        sys.stderr.write(f"x SARIF validation failed: {sarif_errors}\n")
        return 1

    rep_cfg = cfg.get("reporting") if isinstance(cfg.get("reporting"), dict) else {}
    out_dir = Path(str(rep_cfg.get("output_dir") or "deliverables"))
    findings_out = args.findings_out or (str(out_dir / "ui-findings.json") if args.use_config_outputs else None)
    sarif_out = args.sarif_out or (str(out_dir / "ui-report.sarif") if (args.use_config_outputs and rep_cfg.get("sarif", True)) else None)
    html_out = args.html_out or (str(out_dir / "UI_AUDIT_REPORT.html") if (args.use_config_outputs and rep_cfg.get("html", True)) else None)
    pdf_out = args.pdf_out or (str(out_dir / "UI_AUDIT_REPORT.pdf") if (args.use_config_outputs and rep_cfg.get("pdf", True)) else None)

    if findings_out:
        out_p = Path(findings_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report_data, indent=2) + "\n", encoding="utf-8")

    if sarif_out:
        out_p = Path(sarif_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(sarif, indent=2) + "\n", encoding="utf-8")

    if html_out:
        out_p = Path(html_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(render_html_report(report_data), encoding="utf-8")

    pdf_result: dict[str, Any] | None = None
    if pdf_out:
        pdf_result = generate_pdf_report(report_data, Path(pdf_out), engine=args.pdf_engine)

    summary = {
        "health": report_data["health"],
        "gate": gate,
        "sarif_valid": True,
        "sarif_out": sarif_out,
        "html_out": html_out,
        "pdf_out": pdf_out,
        "pdf_engine": pdf_result["engine"] if pdf_result else None,
        "pdf_review": pdf_result["review"] if pdf_result else None,
        "findings_out": findings_out,
    }
    if args.json:
        json.dump(summary, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        h = report_data["health"]
        print(f"Antigravity UI Health Score: {h['overall_score']}/100 (Grade {h['grade']}) | {h['total_findings']} finding(s)")
        for pname, pinfo in h["pillars"].items():
            print(f"  - {pname:<11}: {pinfo['score']:>5} ({pinfo['grade']}, {pinfo['findings']} findings)")
        if pdf_result:
            rev = pdf_result["review"]
            print(
                f"  PDF Report : {pdf_out} (engine={pdf_result['engine']}, "
                f"pages={rev['page_count']}, size={rev['file_size_kb']} KB, review={rev['status']})"
            )
        if not gate["passed"]:
            for msg in gate["failures"]:
                print(f"  [GATE FAIL] {msg}")
    return 1 if (args.fail_on_gate and not gate["passed"]) else 0


if __name__ == "__main__":
    sys.exit(main())
