#!/usr/bin/env python3
"""Executive PDF report generator & automated quality reviewer for Antigravity UI.

Generates publication-grade A4 executive PDF reports from ``ui-findings.json`` (or a live
static scan) with zero mandatory third-party dependencies using a 3-tier renderer:
  1. ``chromium``   — Headless Chrome / Chromium / Edge rendering print-engineered HTML + SVG.
  2. ``weasyprint`` — Optional WeasyPrint with strict offline URL fetcher (zero external loads).
  3. ``stdlib``     — Pure Python stdlib FlateDecode PDF 1.4 vector writer (universal fallback).

Every generated PDF runs through an automated post-generation review (``review_pdf``) that
verifies PDF structure, page count, non-empty size, and HTML/section integrity.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import zlib
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from runtime import PLUGIN_ROOT, load_plugin_version

# ─── Brand Palette (matches assets/logo.svg) ────────────────────────────────

BRAND = {
    "indigo": "#1e1b4b",
    "teal": "#0e7490",
    "sky": "#0284c7",
    "sky_light": "#38bdf8",
    "emerald": "#059669",
    "amber": "#d97706",
    "red": "#dc2626",
    "ink": "#0f172a",
    "slate": "#334155",
    "muted": "#64748b",
    "border": "#e2e8f0",
    "surface": "#f8fafc",
}

SEV_COLORS: dict[str, tuple[str, str]] = {
    "critical": ("#991b1b", "#fee2e2"),
    "high": ("#9a3412", "#ffedd5"),
    "medium": ("#92400e", "#fef3c7"),
    "low": ("#1e40af", "#dbeafe"),
    "info": ("#334155", "#f1f5f9"),
}

SEV_RGB: dict[str, tuple[float, float, float]] = {
    "critical": (0.72, 0.11, 0.11),
    "high": (0.76, 0.25, 0.05),
    "medium": (0.70, 0.43, 0.04),
    "low": (0.12, 0.30, 0.68),
    "info": (0.33, 0.40, 0.49),
}


def _score_color(score: float) -> str:
    if score >= 85:
        return BRAND["emerald"]
    if score >= 65:
        return BRAND["amber"]
    return BRAND["red"]


def _score_rgb(score: float) -> tuple[float, float, float]:
    if score >= 85:
        return (0.02, 0.59, 0.41)
    if score >= 65:
        return (0.85, 0.47, 0.02)
    return (0.86, 0.15, 0.15)


def _hex_to_rgb01(hex_str: str, fallback: tuple[float, float, float] = (0.1, 0.1, 0.1)) -> tuple[float, float, float]:
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) == 6:
        try:
            return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)
        except ValueError:
            pass
    return fallback


def _css_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def _inline_logo_svg(size: int = 52) -> str:
    logo_path = PLUGIN_ROOT / "assets" / "logo.svg"
    if logo_path.is_file():
        raw = logo_path.read_text(encoding="utf-8").strip()
        raw = re.sub(r'width="\d+"', f'width="{size}"', raw, count=1)
        raw = re.sub(r'height="\d+"', f'height="{size}"', raw, count=1)
        return raw
    return ""


# ─── Inline SVG Visualizations (zero external chart dependencies) ───────────


def _svg_score_ring(score: float, grade: str) -> str:
    """Render an inline SVG radial gauge for the 0-100 UI Health Score."""
    clamped = max(0.0, min(100.0, float(score)))
    radius = 56
    circ = 2.0 * math.pi * radius
    dash = (clamped / 100.0) * circ
    color = _score_color(clamped)
    return (
        f'<svg width="150" height="150" viewBox="0 0 150 150" xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="UI Health Score {clamped} out of 100, Grade {html.escape(grade)}">'
        f'<circle cx="75" cy="75" r="{radius}" fill="none" stroke="#e2e8f0" stroke-width="12" />'
        f'<circle cx="75" cy="75" r="{radius}" fill="none" stroke="{color}" stroke-width="12" '
        f'stroke-linecap="round" stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 75 75)" />'
        f'<text x="75" y="72" text-anchor="middle" font-size="30" font-weight="800" fill="{BRAND["ink"]}">{clamped:g}</text>'
        f'<text x="75" y="92" text-anchor="middle" font-size="11" font-weight="600" fill="{BRAND["muted"]}">/ 100 &bull; Grade {html.escape(grade)}</text>'
        f"</svg>"
    )


def _svg_pillar_bars(pillars: dict[str, dict[str, Any]]) -> str:
    """Render an inline SVG horizontal bar chart of active pillar scores."""
    if not pillars:
        return ""
    row_h = 30
    height = max(60, len(pillars) * row_h + 18)
    bar_x = 108
    bar_w = 295
    lines: list[str] = [
        f'<svg width="100%" viewBox="0 0 560 {height}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Pillar Health Scores">'
    ]
    for idx, (name, info) in enumerate(pillars.items()):
        y = 10 + idx * row_h
        p_score = max(0.0, min(100.0, float(info.get("score", 0.0))))
        fill_w = max(2.0, (p_score / 100.0) * bar_w)
        col = _score_color(p_score)
        grade = html.escape(str(info.get("grade", "")))
        cnt = int(info.get("findings", 0))
        lines.append(
            f'<text x="0" y="{y + 15}" font-size="11.5" font-weight="700" fill="{BRAND["slate"]}">{html.escape(name.title())}</text>'
            f'<rect x="{bar_x}" y="{y + 4}" width="{bar_w}" height="14" rx="7" fill="#e2e8f0" />'
            f'<rect x="{bar_x}" y="{y + 4}" width="{fill_w:.1f}" height="14" rx="7" fill="{col}" />'
            f'<text x="{bar_x + bar_w + 14}" y="{y + 15}" font-size="11" font-weight="700" fill="{BRAND["ink"]}">'
            f"{p_score:.1f} ({grade})</text>"
            f'<text x="556" y="{y + 15}" text-anchor="end" font-size="10" fill="{BRAND["muted"]}">{cnt} issue(s)</text>'
        )
    lines.append("</svg>")
    return "\n".join(lines)


def _svg_severity_bar(sev_counts: dict[str, int]) -> str:
    """Render an inline SVG stacked distribution bar across severities."""
    order = ("critical", "high", "medium", "low", "info")
    total = sum(int(sev_counts.get(k, 0)) for k in order)
    if total == 0:
        return (
            '<svg width="100%" viewBox="0 0 560 44" xmlns="http://www.w3.org/2000/svg">'
            '<rect x="0" y="6" width="560" height="14" rx="7" fill="#10b981" />'
            '<text x="0" y="36" font-size="10.5" fill="#059669" font-weight="600">0 findings — clean UI posture</text>'
            "</svg>"
        )
    x = 0.0
    parts: list[str] = ['<svg width="100%" viewBox="0 0 560 46" xmlns="http://www.w3.org/2000/svg">']
    legend_x = 0
    for sev in order:
        cnt = int(sev_counts.get(sev, 0))
        if cnt <= 0:
            continue
        w = (cnt / total) * 560.0
        fg, _bg = SEV_COLORS[sev]
        parts.append(f'<rect x="{x:.1f}" y="4" width="{max(w, 2.0):.1f}" height="16" fill="{fg}" />')
        x += w
        parts.append(
            f'<rect x="{legend_x}" y="30" width="9" height="9" rx="2" fill="{fg}" />'
            f'<text x="{legend_x + 13}" y="38.5" font-size="10" font-weight="600" fill="{BRAND["slate"]}">'
            f"{sev.title()}: {cnt}</text>"
        )
        legend_x += 105
    parts.append("</svg>")
    return "\n".join(parts)


# ─── Print-Engineered HTML Report Builder ───────────────────────────────────


def render_printable_html(report_data: dict[str, Any]) -> str:
    """Render a self-contained, A4 print-engineered executive HTML + SVG report."""
    health = report_data.get("health") or {}
    findings: list[dict[str, Any]] = report_data.get("findings") or []
    stack = report_data.get("stack") or {}
    gate = report_data.get("gate") or {}
    drift = report_data.get("drift") if isinstance(report_data.get("drift"), dict) else None

    project_raw = Path(str(report_data.get("project_root", "."))).name or "Workspace"
    project_name = html.escape(project_raw)
    version = html.escape(str(report_data.get("version") or load_plugin_version()))
    generated_at = html.escape(str(report_data.get("generated_at") or datetime.now(UTC).isoformat())[:19].replace("T", " ") + " UTC")
    score = float(health.get("overall_score", 100.0))
    grade = str(health.get("grade", "A+"))
    pillars = health.get("pillars") or {}
    sev_counts = Counter(str(f.get("severity", "low")).lower() for f in findings)
    live_count = sum(1 for f in findings if f.get("source") == "live")

    tw = stack.get("tailwind") or {}
    bs = stack.get("bootstrap") or {}
    fe_list = ", ".join(stack.get("frontend_frameworks") or []) or "Generic Web"
    style_list = ", ".join(stack.get("styling_engines") or []) or "CSS"
    ui_libs = ", ".join(stack.get("ui_libraries") or []) or "None detected"
    tw_label = f"Tailwind CSS v{tw.get('major_version')}" if tw.get("detected") else "Not detected"
    bs_label = f"Bootstrap v{bs.get('major_version')}" if bs.get("detected") else "Not detected"
    coexist_risk = bool((stack.get("framework_coexistence") or {}).get("collision_risk"))
    dark_detected = bool((stack.get("design_tokens") or {}).get("dark_mode_detected"))
    gate_passed = gate.get("passed", True)
    gate_label = "PASS" if gate_passed else "FAIL"
    gate_cls = "status-pass" if gate_passed else "status-fail"

    # Build TOC entries
    toc_items = [
        ("1", "Executive Summary & Health Score", f"{score:.1f}/100 ({grade})"),
        ("2", "Frontend Stack & Framework Profile", fe_list[:42]),
        ("3", "Prioritized Findings Breakdown", f"{len(findings)} finding(s)"),
        ("4", "Remediation Action Plan & Methodology", "P0 - P3 Roadmap"),
    ]
    toc_html = "\n".join(
        f'<li><span class="toc-title">{num}. {html.escape(title)}</span>'
        f'<span class="toc-meta">{html.escape(meta)}</span></li>'
        for num, title, meta in toc_items
    )

    # Drift banner (when drift data attached)
    drift_html = ""
    if drift and "score_delta" in drift and "counts" in drift:
        delta = float(drift["score_delta"])
        sign = "+" if delta > 0 else ""
        c = drift["counts"]
        lbl = html.escape(str((drift.get("baseline") or {}).get("label", "baseline")))
        tone = "drift-ok" if not drift.get("has_regression") else "drift-warn"
        drift_html = (
            f'<div class="callout {tone}">'
            f"<strong>Drift vs {lbl}:</strong> {sign}{delta:.1f} pts &bull; "
            f"New: {int(c.get('new', 0))} &bull; Regressed: {int(c.get('regressed', 0))} &bull; "
            f"Fixed: {int(c.get('fixed', 0))} &bull; Unchanged: {int(c.get('unchanged', 0))}"
            f"</div>"
        )

    # Findings table rows (capped at 150 rows in PDF to keep print length crisp while noting total)
    max_pdf_rows = 150
    finding_rows: list[str] = []
    for f in findings[:max_pdf_rows]:
        sev = str(f.get("severity", "low")).lower()
        cat = str(f.get("category", "style")).lower()
        rid = html.escape(str(f.get("rule_id", "")))
        loc = html.escape(f"{f.get('file', '')}:{f.get('line', 1)}")
        msg = html.escape(str(f.get("message", "")))
        rem = html.escape(str(f.get("remediation", "")))
        fg_c, bg_c = SEV_COLORS.get(sev, ("#334155", "#f1f5f9"))
        live_tag = '<span class="live-badge">LIVE</span> ' if f.get("source") == "live" else ""
        swatch = ""
        contrast = f.get("contrast")
        if isinstance(contrast, dict) and contrast.get("valid"):
            fg_h = html.escape(str(contrast.get("fg_hex", "#000000")))
            bg_h = html.escape(str(contrast.get("bg_hex", "#ffffff")))
            lc = f" | Lc {contrast['apca_lc']}" if "apca_lc" in contrast else ""
            swatch = (
                f'<span class="swatch" style="color:{fg_h};background:{bg_h};">'
                f'Aa {contrast.get("ratio")}:1{html.escape(lc)}</span>'
            )
        finding_rows.append(
            f"<tr>"
            f'<td><span class="sev-pill" style="color:{fg_c};background:{bg_c};">{html.escape(sev.upper())}</span></td>'
            f'<td><span class="cat-lbl">{html.escape(cat)}</span></td>'
            f"<td>{live_tag}<code>{rid}</code><div class=\"loc\">{loc}</div></td>"
            f'<td><div class="msg">{msg} {swatch}</div>'
            + (f'<div class="rem"><strong>Fix:</strong> {rem}</div>' if rem else "")
            + "</td></tr>"
        )

    truncation_note = ""
    if len(findings) > max_pdf_rows:
        truncation_note = (
            f'<p class="note">Showing top {max_pdf_rows} of {len(findings)} total findings sorted by severity. '
            f"Inspect <code>deliverables/ui-findings.json</code> or <code>UI_AUDIT_REPORT.html</code> for the full list.</p>"
        )

    # Action plan grouped by priority tier
    p0 = [f for f in findings if str(f.get("severity", "")).lower() == "critical"]
    p1 = [f for f in findings if str(f.get("severity", "")).lower() == "high"]
    p2 = [f for f in findings if str(f.get("severity", "")).lower() == "medium"]
    p3 = [f for f in findings if str(f.get("severity", "")).lower() in {"low", "info"}]

    def _tier_block(label: str, items: list[dict[str, Any]], desc: str) -> str:
        if not items:
            return (
                f'<div class="tier-card"><h4>{html.escape(label)} (0 items)</h4>'
                f'<p class="muted">No issues in this priority tier.</p></div>'
            )
        by_rule = Counter(str(x.get("rule_id", "")) for x in items).most_common(6)
        bullets = "".join(
            f"<li><code>{html.escape(rid)}</code> &mdash; {cnt} occurrence(s)</li>" for rid, cnt in by_rule
        )
        return (
            f'<div class="tier-card"><h4>{html.escape(label)} ({len(items)} item(s))</h4>'
            f'<p class="muted">{html.escape(desc)}</p><ul>{bullets}</ul></div>'
        )

    action_cards = "\n".join(
        [
            _tier_block("P0 — Critical / Release Blockers", p0, "Fix immediately before merge or deployment."),
            _tier_block("P1 — High-Impact UI, Framework & A11y Defects", p1, "Resolve in the current sprint to protect usability and compliance."),
            _tier_block("P2 — Medium Maintainability & Token Hygiene", p2, "Schedule alongside component refactors and dark-mode polish."),
            _tier_block("P3 — Low Advisory & Cleanup", p3, "Batch via `emit_patch.py` or incremental cleanup."),
        ]
    )

    css = f"""
@page {{
  size: A4 portrait;
  margin: 18mm 16mm 20mm 16mm;
  @bottom-left {{
    content: "Antigravity UI v{_css_string(version)}";
    font-size: 8pt;
    color: #94a3b8;
  }}
  @bottom-center {{
    content: "Page " counter(page) " of " counter(pages);
    font-size: 8.5pt;
    color: #64748b;
  }}
  @bottom-right {{
    content: "{_css_string(project_raw)} — UI Audit Report";
    font-size: 8pt;
    color: #94a3b8;
  }}
}}
@page :first {{
  margin: 0;
  @bottom-left {{ content: none; }}
  @bottom-center {{ content: none; }}
  @bottom-right {{ content: none; }}
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  font-size: 9.5pt;
  line-height: 1.5;
  color: {BRAND["ink"]};
  background: #ffffff;
}}
.cover {{
  height: 297mm;
  padding: 26mm 22mm 22mm 22mm;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  border-top: 8mm solid {BRAND["teal"]};
  page-break-after: always;
}}
.cover-top {{ display: flex; align-items: center; justify-content: space-between; }}
.cover-brand {{ display: flex; align-items: center; gap: 12px; }}
.cover-brand-name {{ font-size: 13pt; font-weight: 800; color: {BRAND["indigo"]}; letter-spacing: -0.02em; }}
.cover-pill {{
  background: #ecfeff; color: {BRAND["teal"]}; border: 1px solid #a5f3fc;
  padding: 4px 12px; border-radius: 999px; font-size: 8pt; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase;
}}
.cover-center {{ text-align: center; margin: 12mm 0; }}
.cover-center h1 {{ font-size: 28pt; font-weight: 800; color: {BRAND["ink"]}; letter-spacing: -0.03em; margin-bottom: 4mm; }}
.cover-sub {{ font-size: 11pt; color: {BRAND["muted"]}; margin-bottom: 10mm; }}
.cover-gauge {{ display: inline-block; padding: 8mm 14mm; background: {BRAND["surface"]}; border: 1.5px solid {BRAND["border"]}; border-radius: 14px; }}
.cover-meta {{
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px;
  border-top: 1.5px solid {BRAND["border"]}; padding-top: 6mm; font-size: 8.5pt; color: {BRAND["slate"]};
}}
.cover-meta .mk {{ font-size: 7.5pt; text-transform: uppercase; letter-spacing: 0.05em; color: {BRAND["muted"]}; display: block; }}
.section {{ margin-bottom: 10mm; }}
.page-break {{ page-break-before: always; }}
h2 {{
  font-size: 14pt; font-weight: 800; color: {BRAND["indigo"]};
  border-bottom: 2px solid {BRAND["teal"]}; padding-bottom: 2.5mm; margin-bottom: 5mm;
}}
h3 {{ font-size: 11pt; font-weight: 700; color: {BRAND["slate"]}; margin: 4mm 0 2.5mm 0; }}
.toc-list {{ list-style: none; margin-bottom: 8mm; }}
.toc-list li {{
  display: flex; justify-content: space-between; padding: 2.5mm 0;
  border-bottom: 1px solid {BRAND["border"]}; font-size: 10pt;
}}
.toc-title {{ font-weight: 600; color: {BRAND["ink"]}; }}
.toc-meta {{ color: {BRAND["muted"]}; font-size: 9pt; }}
.kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 6mm; }}
.kpi {{
  background: {BRAND["surface"]}; border: 1px solid {BRAND["border"]};
  border-radius: 8px; padding: 3.5mm 4mm;
}}
.kpi-val {{ font-size: 16pt; font-weight: 800; color: {BRAND["ink"]}; line-height: 1.15; }}
.kpi-lbl {{ font-size: 7.5pt; text-transform: uppercase; letter-spacing: 0.04em; color: {BRAND["muted"]}; margin-top: 1mm; }}
.status-pass {{ color: {BRAND["emerald"]}; }}
.status-fail {{ color: {BRAND["red"]}; }}
.card {{
  background: #ffffff; border: 1px solid {BRAND["border"]};
  border-radius: 8px; padding: 4mm 5mm; margin-bottom: 5mm; break-inside: avoid;
}}
.callout {{
  padding: 3.5mm 4.5mm; border-radius: 8px; margin-bottom: 5mm; font-size: 9pt; border: 1px solid {BRAND["border"]};
}}
.drift-ok {{ background: #ecfdf5; border-color: #10b981; color: #065f46; }}
.drift-warn {{ background: #fef2f2; border-color: #ef4444; color: #991b1b; }}
table {{ width: 100%; border-collapse: collapse; font-size: 8.5pt; margin-bottom: 4mm; }}
thead {{ display: table-header-group; }}
tr {{ break-inside: avoid; }}
th, td {{ text-align: left; padding: 2.4mm 2.5mm; border-bottom: 1px solid {BRAND["border"]}; vertical-align: top; }}
th {{
  background: {BRAND["surface"]}; color: {BRAND["muted"]};
  font-size: 7.5pt; text-transform: uppercase; letter-spacing: 0.04em; font-weight: 700;
}}
.sev-pill {{
  display: inline-block; padding: 1.5px 6px; border-radius: 4px;
  font-size: 7pt; font-weight: 800; letter-spacing: 0.03em;
}}
.live-badge {{
  display: inline-block; padding: 1px 5px; border-radius: 3px;
  background: {BRAND["teal"]}; color: #ffffff; font-size: 6.8pt; font-weight: 700;
}}
.cat-lbl {{ font-size: 7.5pt; text-transform: uppercase; color: {BRAND["muted"]}; font-weight: 600; }}
.loc {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 7.5pt; color: {BRAND["muted"]}; margin-top: 1px; word-break: break-all; }}
.msg {{ color: {BRAND["ink"]}; }}
.rem {{ font-size: 8pt; color: {BRAND["slate"]}; margin-top: 2px; }}
.swatch {{
  display: inline-block; padding: 1px 5px; border-radius: 3px;
  border: 1px solid #cbd5e1; font-size: 7.3pt; font-weight: 700; margin-left: 4px;
}}
code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 8pt; }}
.tier-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; margin-bottom: 6mm; }}
.tier-card {{
  background: {BRAND["surface"]}; border: 1px solid {BRAND["border"]};
  border-radius: 8px; padding: 3.5mm 4.5mm; break-inside: avoid;
}}
.tier-card h4 {{ font-size: 9.5pt; color: {BRAND["indigo"]}; margin-bottom: 1.5mm; }}
.tier-card ul {{ margin: 2mm 0 0 4.5mm; font-size: 8.2pt; color: {BRAND["slate"]}; }}
.muted {{ color: {BRAND["muted"]}; font-size: 8.3pt; }}
.note {{ font-size: 8.2pt; color: {BRAND["muted"]}; font-style: italic; margin-top: 2mm; }}
.footer-box {{
  border-top: 1px solid {BRAND["border"]}; padding-top: 4mm; margin-top: 6mm;
  font-size: 8pt; color: {BRAND["muted"]};
}}
"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Antigravity UI Audit Report — {project_name}</title>
<style>{css}</style>
</head>
<body>
  <section class="cover">
    <div class="cover-top">
      <div class="cover-brand">
        {_inline_logo_svg(44)}
        <div>
          <div class="cover-brand-name">Antigravity UI</div>
          <div style="font-size:8pt;color:{BRAND['muted']};">Google Antigravity Native UI Quality Engine</div>
        </div>
      </div>
      <span class="cover-pill">Executive UI Audit Report</span>
    </div>
    <div class="cover-center">
      <h1>{project_name}</h1>
      <div class="cover-sub">Style, CSS Architecture, Tailwind CSS, Bootstrap, WCAG 2.2 + APCA &amp; Design Token Assessment</div>
      <div class="cover-gauge">
        {_svg_score_ring(score, grade)}
        <div style="margin-top:3mm;font-size:9pt;font-weight:700;">
          Quality Gate: <span class="{gate_cls}">{gate_label}</span> &bull; {len(findings)} Finding(s)
        </div>
      </div>
    </div>
    <div class="cover-meta">
      <div><span class="mk">Frontend Stack</span>{html.escape(fe_list)}</div>
      <div><span class="mk">Frameworks</span>{html.escape(tw_label)} / {html.escape(bs_label)}</div>
      <div><span class="mk">Generated</span>{generated_at}</div>
      <div><span class="mk">Styling Engines</span>{html.escape(style_list)}</div>
      <div><span class="mk">Dark Mode</span>{"Detected" if dark_detected else "Not detected"}</div>
      <div><span class="mk">Engine Version</span>Antigravity UI v{version}</div>
    </div>
  </section>

  <div class="section">
    <h2>Table of Contents</h2>
    <ul class="toc-list">{toc_html}</ul>

    <h2>1. Executive Summary &amp; Health Score</h2>
    {drift_html}
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-val" style="color:{_score_color(score)};">{score:.1f}</div><div class="kpi-lbl">Health Score ({html.escape(grade)})</div></div>
      <div class="kpi"><div class="kpi-val">{sev_counts.get("critical", 0) + sev_counts.get("high", 0)}</div><div class="kpi-lbl">Critical &amp; High</div></div>
      <div class="kpi"><div class="kpi-val">{sev_counts.get("medium", 0) + sev_counts.get("low", 0)}</div><div class="kpi-lbl">Medium &amp; Low</div></div>
      <div class="kpi"><div class="kpi-val {gate_cls}">{gate_label}</div><div class="kpi-lbl">CI Gate ({live_count} Live)</div></div>
    </div>

    <div class="card">
      <h3>Pillar Scorecard (0–100, Per-Rule Capped)</h3>
      {_svg_pillar_bars(pillars)}
    </div>

    <div class="card">
      <h3>Severity Distribution</h3>
      {_svg_severity_bar(dict(sev_counts))}
    </div>
  </div>

  <div class="section page-break" style="break-inside:avoid;">
    <h2>2. Frontend Stack &amp; Framework Profile</h2>
    <table>
      <thead><tr><th>Dimension</th><th>Detected Configuration</th></tr></thead>
      <tbody>
        <tr><td><strong>Frontend Frameworks</strong></td><td>{html.escape(fe_list)}</td></tr>
        <tr><td><strong>Styling Engines</strong></td><td>{html.escape(style_list)}</td></tr>
        <tr><td><strong>UI Component Libraries</strong></td><td>{html.escape(ui_libs)}</td></tr>
        <tr><td><strong>Tailwind CSS</strong></td><td>{html.escape(tw_label)}{" (prefix: " + html.escape(str(tw.get("prefix_value"))) + ")" if tw.get("prefix_value") else ""}</td></tr>
        <tr><td><strong>Bootstrap</strong></td><td>{html.escape(bs_label)}</td></tr>
        <tr><td><strong>Coexistence Collision Risk</strong></td><td>{"YES — Tailwind &amp; Bootstrap unisolated" if coexist_risk else "None"}</td></tr>
        <tr><td><strong>Design Tokens &amp; Dark Mode</strong></td><td>{int((stack.get("design_tokens") or {}).get("css_custom_property_count", 0))} CSS custom property declarations; Dark mode: {"Yes" if dark_detected else "No"}</td></tr>
      </tbody>
    </table>
  </div>

  <div class="section">
    <h2>3. Prioritized Findings Breakdown</h2>
    <table>
      <thead><tr><th style="width:11%;">Severity</th><th style="width:12%;">Pillar</th><th style="width:27%;">Rule &amp; Location</th><th>Details &amp; Remediation</th></tr></thead>
      <tbody>
        {"".join(finding_rows) or '<tr><td colspan="4">No UI findings detected.</td></tr>'}
      </tbody>
    </table>
    {truncation_note}
  </div>

  <div class="section">
    <h2>4. Remediation Action Plan &amp; Methodology</h2>
    <div class="tier-grid">{action_cards}</div>
    <div class="footer-box">
      <strong>Scoring &amp; Verification Methodology:</strong> Weighted 0–100 UI Health Score across active pillars
      (Accessibility 25%, Style 20%, Tailwind 15%, Bootstrap 15%, Responsive 15%, Design Tokens 10%) with per-rule
      saturation caps (Critical -36, High -24, Medium -14, Low -6) and WCAG 2.2 AA/AAA + APCA Lc luminance contrast math.
      Generated deterministically by Antigravity UI v{version} on {generated_at}.
    </div>
  </div>
</body>
</html>
"""


# ─── Pure Python Stdlib Vector PDF 1.4 Writer (Universal Zero-Dep Fallback) ─


def _pdf_escape(text: str) -> str:
    """Encode arbitrary Unicode into PDF WinAnsi/ASCII-safe literal string."""
    safe = (
        text.replace("\u2014", "--")
        .replace("\u2013", "-")
        .replace("\u2022", "*")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2192", "->")
    )
    ascii_bytes = safe.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_bytes.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _StdlibPDFDoc:
    """Minimal, spec-compliant A4 PDF 1.4 builder using built-in Type1 Helvetica & Courier fonts."""

    PAGE_W = 595.0
    PAGE_H = 842.0
    MARGIN_L = 44.0
    MARGIN_R = 44.0
    MARGIN_TOP = 54.0
    MARGIN_BOT = 48.0

    def __init__(self, title: str, footer_left: str) -> None:
        self.title = title
        self.footer_left = footer_left
        self.pages: list[list[str]] = []
        self.y = self.PAGE_H - self.MARGIN_TOP
        self.new_page()

    @property
    def content_w(self) -> float:
        return self.PAGE_W - self.MARGIN_L - self.MARGIN_R

    def new_page(self) -> None:
        self.pages.append([])
        self.y = self.PAGE_H - self.MARGIN_TOP

    def _cur(self) -> list[str]:
        return self.pages[-1]

    def ensure_space(self, needed: float) -> None:
        if self.y - needed < self.MARGIN_BOT:
            self.new_page()

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill: tuple[float, float, float] | None = None,
        stroke: tuple[float, float, float] | None = None,
        line_w: float = 0.75,
    ) -> None:
        cmds: list[str] = ["q"]
        if fill is not None:
            cmds.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke is not None:
            cmds.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {line_w:.2f} w")
        cmds.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re")
        if fill is not None and stroke is not None:
            cmds.append("B")
        elif fill is not None:
            cmds.append("f")
        elif stroke is not None:
            cmds.append("S")
        cmds.append("Q")
        self._cur().append(" ".join(cmds))

    def text(
        self,
        x: float,
        y: float,
        s: str,
        size: float = 10.0,
        font: str = "F1",
        color: tuple[float, float, float] = (0.06, 0.09, 0.16),
    ) -> None:
        esc = _pdf_escape(s)
        self._cur().append(
            f"BT {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg /{font} {size:.1f} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({esc}) Tj ET"
        )

    def wrapped_text(
        self,
        x: float,
        s: str,
        width_chars: int = 86,
        size: float = 9.0,
        font: str = "F1",
        color: tuple[float, float, float] = (0.06, 0.09, 0.16),
        leading: float | None = None,
    ) -> None:
        lead = leading or (size * 1.38)
        for line in textwrap.wrap(s, width=max(20, width_chars)) or [""]:
            self.ensure_space(lead)
            self.text(x, self.y, line, size=size, font=font, color=color)
            self.y -= lead

    def section_heading(self, title: str) -> None:
        self.ensure_space(36)
        self.y -= 6
        self.text(self.MARGIN_L, self.y, title, size=13.5, font="F2", color=(0.12, 0.11, 0.29))
        self.y -= 5
        self.rect(self.MARGIN_L, self.y, self.content_w, 1.5, fill=(0.05, 0.45, 0.56))
        self.y -= 14

    def to_bytes(self) -> bytes:
        total_pages = len(self.pages)
        # Stamp page footers onto pages 2..N
        for idx in range(1, total_pages):
            footer_cmds = [
                f"q 0.89 0.91 0.94 RG 0.6 w {self.MARGIN_L:.1f} 34 m {self.PAGE_W - self.MARGIN_R:.1f} 34 l S Q",
                f"BT 0.39 0.45 0.55 rg /F1 8 Tf 1 0 0 1 {self.MARGIN_L:.1f} 22 Tm ({_pdf_escape(self.footer_left)}) Tj ET",
                f"BT 0.39 0.45 0.55 rg /F1 8 Tf 1 0 0 1 {self.PAGE_W - self.MARGIN_R - 58:.1f} 22 Tm (Page {idx + 1} of {total_pages}) Tj ET",
            ]
            self.pages[idx].extend(footer_cmds)

        objects: list[bytes] = []

        def _add_obj(payload: bytes) -> int:
            objects.append(payload)
            return len(objects)

        # 1: Catalog, 2: Pages (placeholders updated after page creation)
        _add_obj(b"")
        _add_obj(b"")
        # 3: Helvetica, 4: Helvetica-Bold, 5: Courier
        f1_id = _add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2_id = _add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        f3_id = _add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")
        assert (f1_id, f2_id, f3_id) == (3, 4, 5)

        page_ids: list[int] = []
        for page_cmds in self.pages:
            stream_raw = "\n".join(page_cmds).encode("latin-1", errors="replace")
            compressed = zlib.compress(stream_raw, level=6)
            content_id = _add_obj(
                f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                + compressed
                + b"\nendstream"
            )
            page_id = _add_obj(
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {self.PAGE_W:.0f} {self.PAGE_H:.0f}] "
                    f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                    f"/Contents {content_id} 0 R >>"
                ).encode("ascii")
            )
            page_ids.append(page_id)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

        info_id = _add_obj(
            f"<< /Title ({_pdf_escape(self.title)}) /Producer (Antigravity UI Stdlib PDF Engine) >>".encode("latin-1")
        )

        buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for idx, obj in enumerate(objects, start=1):
            offsets.append(len(buf))
            buf.extend(f"{idx} 0 obj\n".encode("ascii"))
            buf.extend(obj)
            buf.extend(b"\nendobj\n")

        xref_pos = len(buf)
        buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
        for off in offsets[1:]:
            buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        buf.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {info_id} 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(buf)


def render_stdlib_pdf(report_data: dict[str, Any]) -> bytes:
    """Generate a complete, multi-page vector A4 PDF 1.4 using Python stdlib only."""
    health = report_data.get("health") or {}
    findings: list[dict[str, Any]] = report_data.get("findings") or []
    stack = report_data.get("stack") or {}
    gate = report_data.get("gate") or {}
    drift = report_data.get("drift") if isinstance(report_data.get("drift"), dict) else None

    project_name = Path(str(report_data.get("project_root", "."))).name or "Workspace"
    version = str(report_data.get("version") or load_plugin_version())
    generated_at = str(report_data.get("generated_at") or datetime.now(UTC).isoformat())[:19].replace("T", " ") + " UTC"
    score = float(health.get("overall_score", 100.0))
    grade = str(health.get("grade", "A+"))
    pillars = health.get("pillars") or {}
    sev_counts = Counter(str(f.get("severity", "low")).lower() for f in findings)
    gate_passed = gate.get("passed", True)

    doc = _StdlibPDFDoc(
        title=f"Antigravity UI Audit Report - {project_name}",
        footer_left=f"Antigravity UI v{version} | {project_name}",
    )

    # ── Page 1: Executive Cover Page ─────────────────────────────────────────
    doc.rect(0, doc.PAGE_H - 22, doc.PAGE_W, 22, fill=(0.05, 0.45, 0.56))
    doc.rect(0, doc.PAGE_H - 26, doc.PAGE_W, 4, fill=(0.12, 0.11, 0.29))
    doc.text(doc.MARGIN_L, doc.PAGE_H - 72, "ANTIGRAVITY UI", size=11, font="F2", color=(0.05, 0.45, 0.56))
    doc.text(doc.MARGIN_L, doc.PAGE_H - 88, "EXECUTIVE UI, STYLE & ACCESSIBILITY AUDIT REPORT", size=9, font="F1", color=(0.39, 0.45, 0.55))

    doc.text(doc.MARGIN_L, doc.PAGE_H - 165, project_name[:42], size=26, font="F2", color=(0.06, 0.09, 0.16))
    doc.text(
        doc.MARGIN_L,
        doc.PAGE_H - 190,
        "Style/CSS, Tailwind CSS, Bootstrap, WCAG 2.2 + APCA & Design Tokens",
        size=11,
        font="F1",
        color=(0.39, 0.45, 0.55),
    )

    # Cover score card
    card_y = doc.PAGE_H - 360
    doc.rect(doc.MARGIN_L, card_y, doc.content_w, 130, fill=(0.97, 0.98, 0.99), stroke=(0.89, 0.91, 0.94), line_w=1.2)
    score_rgb = _score_rgb(score)
    doc.rect(doc.MARGIN_L, card_y, 8, 130, fill=score_rgb)
    doc.text(doc.MARGIN_L + 26, card_y + 72, f"{score:.1f} / 100", size=34, font="F2", color=score_rgb)
    doc.text(doc.MARGIN_L + 26, card_y + 44, f"Overall UI Health Grade: {grade}", size=13, font="F2", color=(0.06, 0.09, 0.16))
    gate_str = "PASS" if gate_passed else "FAIL"
    gate_rgb = (0.02, 0.59, 0.41) if gate_passed else (0.86, 0.15, 0.15)
    doc.text(doc.MARGIN_L + 26, card_y + 22, f"CI Quality Gate: {gate_str}  |  Total Findings: {len(findings)}", size=10, font="F2", color=gate_rgb)

    # Metadata block on cover
    tw = stack.get("tailwind") or {}
    bs = stack.get("bootstrap") or {}
    fe = ", ".join(stack.get("frontend_frameworks") or []) or "Generic Web"
    meta_rows = [
        ("Frontend Frameworks", fe),
        ("Tailwind CSS", f"v{tw.get('major_version')}" if tw.get("detected") else "Not detected"),
        ("Bootstrap", f"v{bs.get('major_version')}" if bs.get("detected") else "Not detected"),
        ("Dark Mode", "Detected" if (stack.get("design_tokens") or {}).get("dark_mode_detected") else "Not detected"),
        ("Generated At", generated_at),
        ("Engine Version", f"Antigravity UI v{version} (stdlib PDF 1.4)"),
    ]
    my = 230.0
    doc.rect(doc.MARGIN_L, my + 20, doc.content_w, 1.0, fill=(0.89, 0.91, 0.94))
    for k, v in meta_rows:
        doc.text(doc.MARGIN_L, my, f"{k}:", size=9.5, font="F2", color=(0.39, 0.45, 0.55))
        doc.text(doc.MARGIN_L + 145, my, str(v)[:62], size=9.5, font="F1", color=(0.06, 0.09, 0.16))
        my -= 18

    # ── Page 2: Executive Summary & Pillar Bar Chart ─────────────────────────
    doc.new_page()
    doc.section_heading("1. Executive Summary & Pillar Scorecard")

    if drift and "score_delta" in drift and "counts" in drift:
        delta = float(drift["score_delta"])
        sign = "+" if delta > 0 else ""
        c = drift["counts"]
        lbl = str((drift.get("baseline") or {}).get("label", "baseline"))
        banner_bg = (0.93, 0.99, 0.96) if not drift.get("has_regression") else (0.99, 0.95, 0.95)
        doc.rect(doc.MARGIN_L, doc.y - 20, doc.content_w, 26, fill=banner_bg, stroke=(0.80, 0.85, 0.88))
        doc.text(
            doc.MARGIN_L + 10,
            doc.y - 11,
            f"Drift vs {lbl}: {sign}{delta:.1f} pts | new={c.get('new', 0)}, regressed={c.get('regressed', 0)}, fixed={c.get('fixed', 0)}, unchanged={c.get('unchanged', 0)}",
            size=9,
            font="F2",
            color=(0.06, 0.09, 0.16),
        )
        doc.y -= 34

    # 4 KPI Boxes
    kpi_w = (doc.content_w - 24) / 4.0
    kpis = [
        (f"{score:.1f}", f"Health ({grade})", score_rgb),
        (str(sev_counts.get("critical", 0)), "Critical", SEV_RGB["critical"]),
        (str(sev_counts.get("high", 0)), "High", SEV_RGB["high"]),
        (str(sev_counts.get("medium", 0) + sev_counts.get("low", 0)), "Medium & Low", SEV_RGB["medium"]),
    ]
    for i, (val, lbl, col) in enumerate(kpis):
        kx = doc.MARGIN_L + i * (kpi_w + 8)
        doc.rect(kx, doc.y - 44, kpi_w, 46, fill=(0.97, 0.98, 0.99), stroke=(0.89, 0.91, 0.94))
        doc.text(kx + 10, doc.y - 22, val, size=16, font="F2", color=col)
        doc.text(kx + 10, doc.y - 37, lbl, size=8.5, font="F1", color=(0.39, 0.45, 0.55))
    doc.y -= 62

    # Horizontal Pillar Bar Chart
    doc.text(doc.MARGIN_L, doc.y, "Pillar Scores (0-100, per-rule capped):", size=10.5, font="F2", color=(0.12, 0.11, 0.29))
    doc.y -= 20
    bar_x = doc.MARGIN_L + 85
    bar_w = 290.0
    for pname, info in pillars.items():
        doc.ensure_space(24)
        p_score = max(0.0, min(100.0, float(info.get("score", 0.0))))
        p_grade = str(info.get("grade", ""))
        p_cnt = int(info.get("findings", 0))
        doc.text(doc.MARGIN_L, doc.y, pname.title(), size=9.5, font="F2")
        doc.rect(bar_x, doc.y - 2, bar_w, 11, fill=(0.89, 0.91, 0.94))
        doc.rect(bar_x, doc.y - 2, max(2.0, (p_score / 100.0) * bar_w), 11, fill=_score_rgb(p_score))
        doc.text(bar_x + bar_w + 10, doc.y, f"{p_score:.1f} ({p_grade}) - {p_cnt} issue(s)", size=8.5, font="F1", color=(0.20, 0.25, 0.33))
        doc.y -= 22

    # ── Section 2: Prioritized Findings ──────────────────────────────────────
    doc.y -= 8
    doc.section_heading(f"2. Prioritized Findings Breakdown ({len(findings)} total)")

    if not findings:
        doc.wrapped_text(doc.MARGIN_L, "No UI, styling, framework, or accessibility findings detected.", size=10, color=(0.02, 0.59, 0.41))
    else:
        for idx, f in enumerate(findings[:150], start=1):
            sev = str(f.get("severity", "low")).lower()
            cat = str(f.get("category", "style")).lower()
            rid = str(f.get("rule_id", ""))
            loc = f"{f.get('file', '')}:{f.get('line', 1)}"
            msg = str(f.get("message", ""))
            rem = str(f.get("remediation", ""))
            live_prefix = "[LIVE] " if f.get("source") == "live" else ""

            doc.ensure_space(54)
            # Severity pill + rule + location
            sev_col = SEV_RGB.get(sev, (0.33, 0.40, 0.49))
            doc.rect(doc.MARGIN_L, doc.y - 3, 52, 13, fill=sev_col)
            doc.text(doc.MARGIN_L + 5, doc.y, sev.upper()[:8], size=7.5, font="F2", color=(1.0, 1.0, 1.0))
            doc.text(doc.MARGIN_L + 60, doc.y, f"#{idx} {live_prefix}{rid}  [{cat}]", size=9, font="F2", color=(0.06, 0.09, 0.16))

            # Optional contrast swatch box
            contrast = f.get("contrast")
            if isinstance(contrast, dict) and contrast.get("valid"):
                fg_rgb = _hex_to_rgb01(str(contrast.get("fg_hex", "#000000")))
                bg_rgb = _hex_to_rgb01(str(contrast.get("bg_hex", "#ffffff")), (1.0, 1.0, 1.0))
                sw_x = doc.PAGE_W - doc.MARGIN_R - 72
                doc.rect(sw_x, doc.y - 3, 72, 13, fill=bg_rgb, stroke=(0.75, 0.80, 0.86))
                doc.text(sw_x + 4, doc.y, f"Aa {contrast.get('ratio')}:1", size=7.5, font="F2", color=fg_rgb)

            doc.y -= 13
            doc.text(doc.MARGIN_L + 60, doc.y, loc[:85], size=8, font="F3", color=(0.39, 0.45, 0.55))
            doc.y -= 12
            doc.wrapped_text(doc.MARGIN_L + 60, msg, width_chars=82, size=8.5, font="F1", color=(0.12, 0.16, 0.23))
            if rem:
                doc.wrapped_text(doc.MARGIN_L + 60, f"Fix: {rem}", width_chars=82, size=8.2, font="F1", color=(0.05, 0.45, 0.56))
            doc.rect(doc.MARGIN_L, doc.y + 3, doc.content_w, 0.5, fill=(0.92, 0.94, 0.96))
            doc.y -= 8

    # ── Section 3: Methodology Footer ────────────────────────────────────────
    doc.section_heading("3. Methodology & Remediation Summary")
    doc.wrapped_text(
        doc.MARGIN_L,
        "Weighted 0-100 UI Health Score across active pillars (Accessibility 25%, Style 20%, Tailwind 15%, "
        "Bootstrap 15%, Responsive 15%, Design Tokens 10%) with per-rule saturation caps (Critical -36, "
        "High -24, Medium -14, Low -6) and deterministic WCAG 2.2 AA/AAA + APCA Lc contrast evaluation.",
        width_chars=92,
        size=8.8,
        color=(0.30, 0.36, 0.45),
    )

    return doc.to_bytes()


# ─── Renderer Discovery & Execution ─────────────────────────────────────────


def find_chromium_binary() -> str | None:
    """Locate an installed Chrome / Chromium / Edge binary for headless HTML->PDF export."""
    candidates = [
        os.environ.get("AGY_UI_CHROME"),
        shutil.which("google-chrome"),
        shutil.which("google-chrome-stable"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("msedge"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(cand)
    return None


def _has_weasyprint() -> bool:
    try:
        import weasyprint  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


def detect_pdf_engines() -> dict[str, Any]:
    """Report available PDF rendering backends (for ``agy-ui doctor`` and diagnostics)."""
    chrome = find_chromium_binary()
    weasy = _has_weasyprint()
    preferred = "chromium" if chrome else ("weasyprint" if weasy else "stdlib")
    return {
        "preferred": preferred,
        "chromium": chrome,
        "weasyprint": weasy,
        "stdlib": True,
    }


def _render_via_chromium(html_content: str, pdf_path: Path, chrome_bin: str) -> None:
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="agy-ui-pdf-") as tmpdir:
        html_file = Path(tmpdir) / "report.html"
        html_file.write_text(html_content, encoding="utf-8")
        file_url = html_file.resolve().as_uri()
        base_flags = [
            chrome_bin,
            "--headless",
            "--disable-gpu",
            "--disable-extensions",
            "--disable-sync",
            "--no-first-run",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path.resolve()}",
            file_url,
        ]
        res = subprocess.run(base_flags, capture_output=True, text=True, timeout=60, check=False)
        if res.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
            # Retry with --no-sandbox for restricted Linux containers
            retry_flags = [base_flags[0], "--no-sandbox", *base_flags[1:]]
            res2 = subprocess.run(retry_flags, capture_output=True, text=True, timeout=60, check=False)
            if res2.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
                err = (res2.stderr or res.stderr or "unknown error").strip()[:300]
                raise RuntimeError(f"Headless Chromium PDF export failed: {err}")


def _render_via_weasyprint(html_content: str, pdf_path: Path) -> None:
    from weasyprint import HTML

    def _offline_fetcher(url: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise ValueError(f"Blocked external/file URL in offline PDF renderer: {url}")

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html_content, url_fetcher=_offline_fetcher).write_pdf(str(pdf_path))


# ─── Automated Post-Generation PDF Review (mirrors Antigravity-seo) ─────────


def _count_pdf_pages_stdlib(pdf_bytes: bytes) -> int | None:
    """Count leaf ``/Type /Page`` objects directly from PDF bytes (excluding ``/Pages``)."""
    matches = re.findall(rb"/Type\s*/Page(?![a-zA-Z])", pdf_bytes)
    if matches:
        return len(matches)
    # Fallback: read /Count N inside /Type /Pages catalog
    m = re.search(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", pdf_bytes, re.DOTALL)
    return int(m.group(1)) if m else None


def review_pdf(pdf_path: Path, html_content: str = "", engine: str = "stdlib") -> dict[str, Any]:
    """Verify generated PDF structural integrity, page count, file size, and HTML hygiene."""
    review: dict[str, Any] = {
        "status": "PASS",
        "engine": engine,
        "page_count": None,
        "file_size_kb": None,
        "issues": [],
        "notes": [],
    }

    if not pdf_path.is_file():
        review["issues"].append("PDF file does not exist")
        review["status"] = "FAIL"
        return review

    try:
        raw = pdf_path.read_bytes()
    except OSError as exc:
        review["issues"].append(f"Cannot read PDF: {exc}")
        review["status"] = "FAIL"
        return review

    review["file_size_kb"] = round(len(raw) / 1024.0, 1)
    if len(raw) < 512:
        review["issues"].append(f"PDF file is suspiciously small ({len(raw)} bytes)")
    if not raw.startswith(b"%PDF-"):
        review["issues"].append("Missing %PDF- header signature")
    if b"%%EOF" not in raw[-1024:]:
        review["issues"].append("Missing %%EOF trailer marker")

    # Prefer pypdf if installed; fall back to pure-stdlib PDF page counter
    try:
        from pypdf import PdfReader

        review["page_count"] = len(PdfReader(str(pdf_path)).pages)
    except Exception:
        review["page_count"] = _count_pdf_pages_stdlib(raw)

    if review["page_count"] is not None and review["page_count"] < 1:
        review["issues"].append("PDF contains zero pages")

    if html_content:
        empty_imgs = re.findall(r'<img[^>]*src=""[^>]*>', html_content)
        if empty_imgs:
            review["issues"].append(f"{len(empty_imgs)} empty <img> tag(s) detected")
        tables = re.findall(r"<table>.*?</table>", html_content, re.DOTALL)
        if len(tables) != len(set(tables)):
            review["issues"].append("Duplicate HTML tables detected")

    if review["issues"]:
        review["status"] = f"WARN ({len(review['issues'])} issues)"
    return review


def generate_pdf_report(
    report_data: dict[str, Any],
    pdf_out: Path,
    engine: str = "auto",
) -> dict[str, Any]:
    """Generate an executive PDF report and run automated post-generation quality review."""
    html_content = render_printable_html(report_data)
    chosen = engine.lower().strip()
    used_engine = chosen
    fallback_notes: list[str] = []

    if chosen == "auto":
        chrome = find_chromium_binary()
        if chrome:
            try:
                _render_via_chromium(html_content, pdf_out, chrome)
                used_engine = "chromium"
            except Exception as exc:
                fallback_notes.append(f"chromium fallback: {exc}")
                used_engine = "stdlib"
        elif _has_weasyprint():
            try:
                _render_via_weasyprint(html_content, pdf_out)
                used_engine = "weasyprint"
            except Exception as exc:
                fallback_notes.append(f"weasyprint fallback: {exc}")
                used_engine = "stdlib"
        else:
            used_engine = "stdlib"

        if used_engine == "stdlib":
            pdf_out.parent.mkdir(parents=True, exist_ok=True)
            pdf_out.write_bytes(render_stdlib_pdf(report_data))
    elif chosen == "chromium":
        chrome = find_chromium_binary()
        if not chrome:
            raise RuntimeError("Chromium/Chrome binary not found on PATH; use --pdf-engine auto or stdlib.")
        _render_via_chromium(html_content, pdf_out, chrome)
    elif chosen == "weasyprint":
        if not _has_weasyprint():
            raise RuntimeError("weasyprint is not installed; use --pdf-engine auto or stdlib.")
        _render_via_weasyprint(html_content, pdf_out)
    elif chosen == "stdlib":
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        pdf_out.write_bytes(render_stdlib_pdf(report_data))
    else:
        raise ValueError(f"Unsupported PDF engine: {engine!r} (expected auto, chromium, weasyprint, stdlib)")

    review = review_pdf(pdf_out, html_content=html_content if used_engine != "stdlib" else "", engine=used_engine)
    review["notes"].extend(fallback_notes)
    return {
        "pdf_out": str(pdf_out),
        "engine": used_engine,
        "review": review,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate and review an executive PDF UI audit report.")
    parser.add_argument("--input", help="Path to ui-findings.json.")
    parser.add_argument("--scan", help="Run a fresh full static scan on this directory before generating PDF.")
    parser.add_argument("--pdf-out", default="deliverables/UI_AUDIT_REPORT.pdf", help="Destination PDF file path.")
    parser.add_argument(
        "--engine",
        choices=["auto", "chromium", "weasyprint", "stdlib"],
        default="auto",
        help="PDF rendering backend (default: auto -> chromium -> weasyprint -> stdlib).",
    )
    parser.add_argument("--html-out", help="Optional path to also save the print-engineered HTML source.")
    parser.add_argument("--json", action="store_true", help="Output JSON summary including automated PDF review.")
    args = parser.parse_args(argv)

    if args.input:
        report_data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    else:
        from generate_ui_report import run_full_static_scan

        report_data = run_full_static_scan(Path(args.scan or "."))

    if args.html_out:
        hp = Path(args.html_out)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(render_printable_html(report_data), encoding="utf-8")

    result = generate_pdf_report(report_data, Path(args.pdf_out), engine=args.engine)
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        rev = result["review"]
        print(
            f"Generated PDF report: {result['pdf_out']} "
            f"(engine={result['engine']}, pages={rev['page_count']}, "
            f"size={rev['file_size_kb']} KB, review={rev['status']})"
        )
    return 0 if result["review"]["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
