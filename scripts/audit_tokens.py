#!/usr/bin/env python3
"""Design token consistency, dark-mode parity, responsive breakpoint, overflow & touch target auditor."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from audit_a11y_contrast import parse_color
from audit_css import _extract_css_blocks, _strip_comments_preserve_lines
from runtime import filter_findings, iter_project_files, load_ui_config, safe_read_text

STYLE_EXTS = frozenset({".css", ".scss", ".sass", ".less"})
TEMPLATE_EXTS = frozenset(
    {".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro", ".blade.php", ".jinja", ".jinja2", ".twig", ".erb"}
)

BOOTSTRAP_BPS = frozenset({576, 992, 1200, 1400})
TAILWIND_BPS = frozenset({640, 1024, 1280, 1536})

_HEX_COLOR_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_MEDIA_PX_RE = re.compile(r"@media[^{]*?(?:min|max)-width\s*:\s*(\d+)px", re.IGNORECASE)
_FIXED_WIDTH_RE = re.compile(r"(?<![a-z-])width\s*:\s*(\d+)px\s*;", re.IGNORECASE)
_INTERACTIVE_CLASS_RE = re.compile(
    r"""<(?:button|a)\b[^>]*\b(?:class|className)\s*=\s*["']([^"']*)["']""", re.IGNORECASE
)
_CLASS_STR_RE = re.compile(r"""\b(?:class|className)\s*=\s*["']([^"']+)["']""")
_TW_SIZE_TOKEN_RE = re.compile(r"\b(w|h|size)-(\d+(?:\.\d+)?|\[\d+(?:\.\d+)?px\]|px)\b")
_DARK_SELECTOR_RE = re.compile(r"""prefers-color-scheme\s*:\s*dark|\[data-(?:bs-)?theme\s*=\s*["']dark["']\]|\.dark\b""")
_SEMANTIC_THEME_TOKEN_RE = re.compile(
    r"^--(?:color-)?(?:bg|background|surface|card|panel|canvas|text|fg|foreground|ink|muted|border|divider)\b",
    re.IGNORECASE,
)
_LIGHT_SURFACE_CLASSES = frozenset(
    {"bg-white", "bg-slate-50", "bg-gray-50", "bg-zinc-50", "bg-neutral-50", "bg-stone-50", "bg-light"}
)
_LIGHT_TEXT_CLASSES = frozenset(
    {"text-black", "text-slate-900", "text-slate-950", "text-gray-900", "text-gray-950", "text-zinc-900", "text-neutral-900"}
)


def _rgb_distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _nearest_token(
    rgb: tuple[int, int, int], color_tokens: dict[str, tuple[int, int, int]]
) -> tuple[str | None, float]:
    best_name: str | None = None
    best_dist = float("inf")
    for name, tok_rgb in color_tokens.items():
        d = _rgb_distance(rgb, tok_rgb)
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name, best_dist


def _tw_size_to_px(val: str) -> float | None:
    if val == "px":
        return 1.0
    if val.startswith("[") and val.endswith("px]"):
        try:
            return float(val[1:-3])
        except ValueError:
            return None
    try:
        # Standard Tailwind spacing unit: 1 = 0.25rem = 4px
        return float(val) * 4.0
    except ValueError:
        return None


def _padding_px_bonus(cls_str: str) -> float:
    """Estimate vertical/horizontal padding added by Tailwind p-/px-/py- classes."""
    bonus = 0.0
    for m in re.finditer(r"\b(?:p|px|py)-(\d+(?:\.\d+)?)\b", cls_str):
        try:
            bonus = max(bonus, float(m.group(1)) * 8.0)
        except ValueError:
            continue
    return bonus


def audit_tokens_and_responsive(project_root: Path) -> dict[str, Any]:
    """Audit design tokens, dark-mode parity, breakpoint harmony, overflow risks & touch targets."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    min_target_px = int(cfg.get("accessibility", {}).get("min_touch_target_px", 24))

    style_files = iter_project_files(root, STYLE_EXTS, config=cfg)
    template_files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)

    findings: list[dict[str, Any]] = []
    color_tokens: dict[str, tuple[int, int, int]] = {}
    root_semantic_tokens: dict[str, tuple[str, int]] = {}
    dark_override_tokens: set[str] = set()
    all_breakpoints: set[int] = set()
    hardcoded_colors: list[tuple[str, int, str, tuple[int, int, int]]] = []
    has_root_tokens = False
    has_dark_tokens = False

    # Pass 1: Discover declared design tokens & dark-mode overrides
    for sf in style_files:
        raw_text = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        is_prep = sf.suffix.lower() in {".scss", ".sass", ".less"}
        clean = _strip_comments_preserve_lines(raw_text, strip_line_comments=is_prep)

        if ":root" in clean or "@theme" in clean:
            has_root_tokens = True
        if _DARK_SELECTOR_RE.search(clean):
            has_dark_tokens = True

        for m in re.finditer(r"(--[a-zA-Z][a-zA-Z0-9_-]*|\$[a-zA-Z][a-zA-Z0-9_-]*)\s*:\s*([^;\n]+);", clean):
            tok_name = m.group(1)
            tok_val = m.group(2).strip()
            rgb = parse_color(tok_val)
            if rgb is not None:
                color_tokens[tok_name] = rgb

        # Separate :root/@theme tokens from dark-mode block token overrides
        for blk in _extract_css_blocks(clean):
            hdr = blk["header"].lower()
            body = blk["body"]
            is_dark_blk = bool(_DARK_SELECTOR_RE.search(hdr))
            is_root_blk = (":root" in hdr or "@theme" in hdr) and not is_dark_blk
            if is_dark_blk:
                for vm in re.finditer(r"(--[a-zA-Z][a-zA-Z0-9_-]*)\s*:", body):
                    dark_override_tokens.add(vm.group(1))
            elif is_root_blk:
                for vm in re.finditer(r"(--[a-zA-Z][a-zA-Z0-9_-]*)\s*:\s*([^;\n]+);", body):
                    tname = vm.group(1)
                    if parse_color(vm.group(2).strip()) is not None and _SEMANTIC_THEME_TOKEN_RE.match(tname):
                        root_semantic_tokens.setdefault(tname, (rel, blk["line"]))

    # Pass 2: Audit stylesheets for hardcoded color drift, mixed breakpoints & fixed-width overflow
    for sf in style_files:
        raw_text = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        is_prep = sf.suffix.lower() in {".scss", ".sass", ".less"}
        clean = _strip_comments_preserve_lines(raw_text, strip_line_comments=is_prep)

        for m in _MEDIA_PX_RE.finditer(clean):
            all_breakpoints.add(int(m.group(1)))

        # Hardcoded colors outside token declarations
        for line_idx, line in enumerate(clean.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith(("--", "$", "/*", "//", "*")):
                continue
            for cm in _HEX_COLOR_RE.finditer(line):
                hex_val = cm.group(0).lower()
                rgb = parse_color(hex_val)
                if rgb is not None:
                    hardcoded_colors.append((rel, line_idx, hex_val, rgb))

        # Fixed large width without max-width: 100%
        for m in _FIXED_WIDTH_RE.finditer(clean):
            px_val = int(m.group(1))
            if px_val >= 480:
                line_no = clean.count("\n", 0, m.start()) + 1
                window = clean[max(0, m.start() - 120) : min(len(clean), m.end() + 120)]
                if "max-width" not in window:
                    findings.append(
                        {
                            "rule_id": "responsive-fixed-width-overflow",
                            "severity": "high" if px_val >= 768 else "medium",
                            "category": "responsive",
                            "file": rel,
                            "line": line_no,
                            "message": f"Fixed 'width: {px_val}px' without 'max-width: 100%' risks horizontal overflow on mobile viewports.",
                            "remediation": f"Use 'max-width: {px_val}px; width: 100%;' or CSS min(100%, {px_val}px).",
                        }
                    )

    # Dark-mode CSS token parity diff
    missing_dark_tokens: list[str] = []
    if has_dark_tokens and root_semantic_tokens:
        for tok_name, (rel, line_no) in sorted(root_semantic_tokens.items()):
            if tok_name not in dark_override_tokens:
                missing_dark_tokens.append(tok_name)
                findings.append(
                    {
                        "rule_id": "tokens-dark-mode-missing-override",
                        "severity": "medium",
                        "category": "tokens",
                        "file": rel,
                        "line": line_no,
                        "message": f"Semantic theme token '{tok_name}' is defined in :root/@theme without a dark-mode override.",
                        "remediation": f"Override '{tok_name}' inside your dark theme selector (.dark / [data-theme=\"dark\"] / prefers-color-scheme: dark).",
                    }
                )

    # Report hardcoded color drift when design tokens exist (or excessive unique raw hex sprawl)
    unique_raw_hex = {h for _, _, h, _ in hardcoded_colors}
    if color_tokens and hardcoded_colors:
        seen_drift: set[tuple[str, str]] = set()
        for rel, line_no, hex_val, rgb in hardcoded_colors:
            if (rel, hex_val) in seen_drift:
                continue
            seen_drift.add((rel, hex_val))
            nearest, dist = _nearest_token(rgb, color_tokens)
            if nearest and dist <= 45.0:
                findings.append(
                    {
                        "rule_id": "tokens-hardcoded-color-drift",
                        "severity": "medium",
                        "category": "tokens",
                        "file": rel,
                        "line": line_no,
                        "message": f"Hardcoded color '{hex_val}' duplicates or drifts near declared token '{nearest}'.",
                        "remediation": f"Replace '{hex_val}' with 'var({nearest})' (or '{nearest}' in SCSS) to keep theming consistent.",
                    }
                )
    elif len(unique_raw_hex) >= 12 and style_files:
        findings.append(
            {
                "rule_id": "tokens-no-color-system",
                "severity": "medium",
                "category": "tokens",
                "file": style_files[0].relative_to(root).as_posix() if root.is_dir() else style_files[0].name,
                "line": 1,
                "message": f"Found {len(unique_raw_hex)} unique hardcoded hex colors with zero declared CSS/SCSS color tokens.",
                "remediation": "Consolidate repeated palette colors into :root CSS custom properties or Tailwind @theme tokens.",
            }
        )

    # Breakpoint scale mismatch check (Bootstrap vs Tailwind scales mixed in custom media queries)
    has_bs_bp = bool(all_breakpoints.intersection(BOOTSTRAP_BPS))
    has_tw_bp = bool(all_breakpoints.intersection(TAILWIND_BPS))
    if has_bs_bp and has_tw_bp and style_files:
        findings.append(
            {
                "rule_id": "responsive-mixed-breakpoint-scales",
                "severity": "medium",
                "category": "responsive",
                "file": style_files[0].relative_to(root).as_posix() if root.is_dir() else style_files[0].name,
                "line": 1,
                "message": f"Custom @media queries mix Bootstrap and Tailwind breakpoint scales: {sorted(all_breakpoints)}px.",
                "remediation": "Align custom media queries to a single canonical breakpoint scale to avoid awkward layout gaps.",
            }
        )

    # Check whether templates use Tailwind dark: variants anywhere
    template_texts = [(tf, safe_read_text(tf)) for tf in template_files]
    has_tw_dark_mode = any(re.search(r"\bdark:[a-z]", txt) for _, txt in template_texts)

    # Touch target minimum size checks (honoring configured min_touch_target_px) & Tailwind dark-pair parity
    for tf, text in template_texts:
        rel = tf.relative_to(root).as_posix() if root.is_dir() else tf.name
        for m in _INTERACTIVE_CLASS_RE.finditer(text):
            cls_str = m.group(1)
            if re.search(r"\b(?:min-w-|min-h-)", cls_str):
                continue
            small_dims: list[tuple[str, float]] = []
            for sm in _TW_SIZE_TOKEN_RE.finditer(cls_str):
                axis, val_s = sm.group(1), sm.group(2)
                px = _tw_size_to_px(val_s)
                if px is not None and px < min_target_px:
                    small_dims.append((f"{axis}-{val_s}", px))
            has_explicit_small_box = (
                any(tok.startswith("size-") for tok, _ in small_dims)
                or (
                    any(tok.startswith("w-") for tok, _ in small_dims)
                    and any(tok.startswith("h-") for tok, _ in small_dims)
                )
            )
            if has_explicit_small_box:
                pad_bonus = _padding_px_bonus(cls_str)
                min_dim = min(px for _, px in small_dims)
                # Explicit Tailwind w-/h- with border-box caps size unless padding exceeds dimension
                if pad_bonus == 0.0 or (min_dim < min_target_px and pad_bonus < min_target_px):
                    line_no = text.count("\n", 0, m.start()) + 1
                    labels = ", ".join(tok for tok, _ in small_dims[:3])
                    findings.append(
                        {
                            "rule_id": "responsive-tiny-touch-target",
                            "severity": "medium",
                            "category": "responsive",
                            "file": rel,
                            "line": line_no,
                            "message": (
                                f"Interactive control uses tiny size utilities ({labels}) "
                                f"below WCAG 2.2 {min_target_px}px minimum target size."
                            ),
                            "remediation": (
                                f"Ensure interactive buttons/links have at least {min_target_px}x{min_target_px}px "
                                "(44x44px recommended) clickable hit area via min-w/min-h or padding."
                            ),
                        }
                    )

        # Tailwind dark-mode pair parity check (when Tailwind dark mode is active in the project)
        if has_tw_dark_mode:
            for cm in _CLASS_STR_RE.finditer(text):
                cls_tokens = cm.group(1).split()
                cls_set = set(cls_tokens)
                light_bgs = sorted(cls_set.intersection(_LIGHT_SURFACE_CLASSES))
                light_texts = sorted(cls_set.intersection(_LIGHT_TEXT_CLASSES))
                has_dark_bg = any(t.startswith("dark:bg-") for t in cls_tokens)
                has_dark_text = any(t.startswith("dark:text-") for t in cls_tokens)
                line_no = text.count("\n", 0, cm.start()) + 1
                if light_bgs and not has_dark_bg:
                    findings.append(
                        {
                            "rule_id": "tokens-tailwind-missing-dark-pair",
                            "severity": "low",
                            "category": "tokens",
                            "file": rel,
                            "line": line_no,
                            "message": f"Light surface utility '{light_bgs[0]}' lacks a paired 'dark:bg-*' class in a dark-mode enabled project.",
                            "remediation": f"Pair '{light_bgs[0]}' with a dark surface (e.g. 'dark:bg-slate-900') or use semantic theme tokens.",
                        }
                    )
                if light_texts and not has_dark_text:
                    findings.append(
                        {
                            "rule_id": "tokens-tailwind-missing-dark-pair",
                            "severity": "low",
                            "category": "tokens",
                            "file": rel,
                            "line": line_no,
                            "message": f"Dark-on-light text utility '{light_texts[0]}' lacks a paired 'dark:text-*' class in a dark-mode enabled project.",
                            "remediation": f"Pair '{light_texts[0]}' with a light foreground (e.g. 'dark:text-slate-100') or use semantic theme tokens.",
                        }
                    )

    findings = filter_findings(findings, root, cfg)
    sev_counts = Counter(f["severity"] for f in findings)
    return {
        "project_root": str(root),
        "style_files_scanned": len(style_files),
        "template_files_scanned": len(template_files),
        "metrics": {
            "declared_color_tokens": len(color_tokens),
            "unique_hardcoded_hex_colors": len(unique_raw_hex),
            "custom_breakpoints_px": sorted(all_breakpoints),
            "has_root_tokens": has_root_tokens,
            "has_dark_theme_tokens": has_dark_tokens or has_tw_dark_mode,
            "missing_dark_token_overrides": missing_dark_tokens,
            "min_touch_target_px": min_target_px,
        },
        "total_findings": len(findings),
        "severity_counts": dict(sev_counts),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit design tokens, dark-mode parity, breakpoints, overflow & touch targets.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or file.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    result = audit_tokens_and_responsive(Path(args.path))
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(
            f"Design Tokens & Responsive Audit: {result['metrics']['declared_color_tokens']} color token(s), "
            f"{result['total_findings']} finding(s)"
        )
        for f in result["findings"][:40]:
            print(f"  [{f['severity'].upper():<8}] {f['file']}:{f['line']} {f['rule_id']}: {f['message']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
