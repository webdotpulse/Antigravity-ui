#!/usr/bin/env python3
"""Exact WCAG 2.2 + APCA color contrast calculator and static UI accessibility scanner."""

from __future__ import annotations

import argparse
import colorsys
import json
import math
import re
import sys
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from runtime import (
    filter_findings,
    iter_project_files,
    load_ui_config,
    mask_jsx_expressions,
    safe_read_text,
)

TEMPLATE_EXTS = frozenset(
    {
        ".html",
        ".htm",
        ".jsx",
        ".tsx",
        ".vue",
        ".svelte",
        ".astro",
        ".blade.php",
        ".jinja",
        ".jinja2",
        ".twig",
        ".erb",
    }
)

# Common named CSS colors
NAMED_COLORS: dict[str, str] = {
    "white": "#ffffff",
    "black": "#000000",
    "red": "#ff0000",
    "green": "#008000",
    "blue": "#0000ff",
    "yellow": "#ffff00",
    "cyan": "#00ffff",
    "magenta": "#ff00ff",
    "gray": "#808080",
    "grey": "#808080",
    "lightgray": "#d3d3d3",
    "lightgrey": "#d3d3d3",
    "darkgray": "#a9a9a9",
    "darkgrey": "#a9a9a9",
    "silver": "#c0c0c0",
    "navy": "#000080",
    "teal": "#008080",
    "orange": "#ffa500",
    "purple": "#800080",
    "indigo": "#4b0082",
    "pink": "#ffc0cb",
    "crimson": "#dc143c",
    "coral": "#ff7f50",
    "gold": "#ffd700",
    "rebeccapurple": "#663399",
    "transparent": "#00000000",
}

# Complete Tailwind CSS color palette (all 22 families x 11 shades)
TAILWIND_PALETTE: dict[str, str] = {
    "white": "#ffffff",
    "black": "#000000",
    "transparent": "#00000000",
    "slate-50": "#f8fafc", "slate-100": "#f1f5f9", "slate-200": "#e2e8f0", "slate-300": "#cbd5e1",
    "slate-400": "#94a3b8", "slate-500": "#64748b", "slate-600": "#475569", "slate-700": "#334155",
    "slate-800": "#1e293b", "slate-900": "#0f172a", "slate-950": "#020617",
    "gray-50": "#f9fafb", "gray-100": "#f3f4f6", "gray-200": "#e5e7eb", "gray-300": "#d1d5db",
    "gray-400": "#9ca3af", "gray-500": "#6b7280", "gray-600": "#4b5563", "gray-700": "#374151",
    "gray-800": "#1f2937", "gray-900": "#111827", "gray-950": "#030712",
    "zinc-50": "#fafafa", "zinc-100": "#f4f4f5", "zinc-200": "#e4e4e7", "zinc-300": "#d4d4d8",
    "zinc-400": "#a1a1aa", "zinc-500": "#71717a", "zinc-600": "#52525b", "zinc-700": "#3f3f46",
    "zinc-800": "#27272a", "zinc-900": "#18181b", "zinc-950": "#09090b",
    "neutral-50": "#fafafa", "neutral-100": "#f5f5f5", "neutral-200": "#e5e5e5", "neutral-300": "#d4d4d4",
    "neutral-400": "#a3a3a3", "neutral-500": "#737373", "neutral-600": "#525252", "neutral-700": "#404040",
    "neutral-800": "#262626", "neutral-900": "#171717", "neutral-950": "#0a0a0a",
    "stone-50": "#fafaf9", "stone-100": "#f5f5f4", "stone-200": "#e7e5e4", "stone-300": "#d6d3d1",
    "stone-400": "#a8a29e", "stone-500": "#78716c", "stone-600": "#57534e", "stone-700": "#44403c",
    "stone-800": "#292524", "stone-900": "#1c1917", "stone-950": "#0c0a09",
    "red-50": "#fef2f2", "red-100": "#fee2e2", "red-200": "#fecaca", "red-300": "#fca5a5",
    "red-400": "#f87171", "red-500": "#ef4444", "red-600": "#dc2626", "red-700": "#b91c1c",
    "red-800": "#991b1b", "red-900": "#7f1d1d", "red-950": "#450a0a",
    "orange-50": "#fff7ed", "orange-100": "#ffedd5", "orange-200": "#fed7aa", "orange-300": "#fdba74",
    "orange-400": "#fb923c", "orange-500": "#f97316", "orange-600": "#ea580c", "orange-700": "#c2410c",
    "orange-800": "#9a3412", "orange-900": "#7c2d12", "orange-950": "#431407",
    "amber-50": "#fffbeb", "amber-100": "#fef3c7", "amber-200": "#fde68a", "amber-300": "#fcd34d",
    "amber-400": "#fbbf24", "amber-500": "#f59e0b", "amber-600": "#d97706", "amber-700": "#b45309",
    "amber-800": "#92400e", "amber-900": "#78350f", "amber-950": "#451a03",
    "yellow-50": "#fefce8", "yellow-100": "#fef9c3", "yellow-200": "#fef08a", "yellow-300": "#fde047",
    "yellow-400": "#facc15", "yellow-500": "#eab308", "yellow-600": "#ca8a04", "yellow-700": "#a16207",
    "yellow-800": "#854d0e", "yellow-900": "#713f12", "yellow-950": "#422006",
    "lime-50": "#f7fee7", "lime-100": "#ecfccb", "lime-200": "#d9f99d", "lime-300": "#bef264",
    "lime-400": "#a3e635", "lime-500": "#84cc16", "lime-600": "#65a30d", "lime-700": "#4d7c0f",
    "lime-800": "#3f6212", "lime-900": "#365314", "lime-950": "#1a2e05",
    "green-50": "#f0fdf4", "green-100": "#dcfce7", "green-200": "#bbf7d0", "green-300": "#86efac",
    "green-400": "#4ade80", "green-500": "#22c55e", "green-600": "#16a34a", "green-700": "#15803d",
    "green-800": "#166534", "green-900": "#14532d", "green-950": "#052e16",
    "emerald-50": "#ecfdf5", "emerald-100": "#d1fae5", "emerald-200": "#a7f3d0", "emerald-300": "#6ee7b7",
    "emerald-400": "#34d399", "emerald-500": "#10b981", "emerald-600": "#059669", "emerald-700": "#047857",
    "emerald-800": "#065f46", "emerald-900": "#064e3b", "emerald-950": "#022c22",
    "teal-50": "#f0fdfa", "teal-100": "#ccfbf1", "teal-200": "#99f6e4", "teal-300": "#5eead4",
    "teal-400": "#2dd4bf", "teal-500": "#14b8a6", "teal-600": "#0d9488", "teal-700": "#0f766e",
    "teal-800": "#115e59", "teal-900": "#134e4a", "teal-950": "#042f2e",
    "cyan-50": "#ecfeff", "cyan-100": "#cffafe", "cyan-200": "#a5f3fc", "cyan-300": "#67e8f9",
    "cyan-400": "#22d3ee", "cyan-500": "#06b6d4", "cyan-600": "#0891b2", "cyan-700": "#0e7490",
    "cyan-800": "#155e75", "cyan-900": "#164e63", "cyan-950": "#083344",
    "sky-50": "#f0f9ff", "sky-100": "#e0f2fe", "sky-200": "#bae6fd", "sky-300": "#7dd3fc",
    "sky-400": "#38bdf8", "sky-500": "#0ea5e9", "sky-600": "#0284c7", "sky-700": "#0369a1",
    "sky-800": "#075985", "sky-900": "#0c4a6e", "sky-950": "#082f49",
    "blue-50": "#eff6ff", "blue-100": "#dbeafe", "blue-200": "#bfdbfe", "blue-300": "#93c5fd",
    "blue-400": "#60a5fa", "blue-500": "#3b82f6", "blue-600": "#2563eb", "blue-700": "#1d4ed8",
    "blue-800": "#1e40af", "blue-900": "#1e3a8a", "blue-950": "#172554",
    "indigo-50": "#eef2ff", "indigo-100": "#e0e7ff", "indigo-200": "#c7d2fe", "indigo-300": "#a5b4fc",
    "indigo-400": "#818cf8", "indigo-500": "#6366f1", "indigo-600": "#4f46e5", "indigo-700": "#4338ca",
    "indigo-800": "#3730a3", "indigo-900": "#312e81", "indigo-950": "#1e1b4b",
    "violet-50": "#f5f3ff", "violet-100": "#ede9fe", "violet-200": "#ddd6fe", "violet-300": "#c4b5fd",
    "violet-400": "#a78bfa", "violet-500": "#8b5cf6", "violet-600": "#7c3aed", "violet-700": "#6d28d9",
    "violet-800": "#5b21b6", "violet-900": "#4c1d95", "violet-950": "#2e1065",
    "purple-50": "#faf5ff", "purple-100": "#f3e8ff", "purple-200": "#e9d5ff", "purple-300": "#d8b4fe",
    "purple-400": "#c084fc", "purple-500": "#a855f7", "purple-600": "#9333ea", "purple-700": "#7e22ce",
    "purple-800": "#6b21a8", "purple-900": "#581c87", "purple-950": "#3b0764",
    "fuchsia-50": "#fdf4ff", "fuchsia-100": "#fae8ff", "fuchsia-200": "#f5d0fe", "fuchsia-300": "#f0abfc",
    "fuchsia-400": "#e879f9", "fuchsia-500": "#d946ef", "fuchsia-600": "#c026d3", "fuchsia-700": "#a21caf",
    "fuchsia-800": "#86198f", "fuchsia-900": "#701a75", "fuchsia-950": "#4a044e",
    "pink-50": "#fdf2f8", "pink-100": "#fce7f3", "pink-200": "#fbcfe8", "pink-300": "#f9a8d4",
    "pink-400": "#f472b6", "pink-500": "#ec4899", "pink-600": "#db2777", "pink-700": "#be185d",
    "pink-800": "#9d174d", "pink-900": "#831843", "pink-950": "#500724",
    "rose-50": "#fff1f2", "rose-100": "#ffe4e6", "rose-200": "#fecdd3", "rose-300": "#fda4af",
    "rose-400": "#fb7185", "rose-500": "#f43f5e", "rose-600": "#e11d48", "rose-700": "#be123c",
    "rose-800": "#9f1239", "rose-900": "#881337", "rose-950": "#4c0519",
}

# Bootstrap 5.3 default light-mode semantic colors
BOOTSTRAP_PALETTE: dict[str, str] = {
    "primary": "#0d6efd",
    "secondary": "#6c757d",
    "success": "#198754",
    "info": "#0dcaf0",
    "warning": "#ffc107",
    "danger": "#dc3545",
    "light": "#f8f9fa",
    "dark": "#212529",
    "white": "#ffffff",
    "black": "#000000",
    "muted": "#6c757d",
    "body": "#212529",
    "body-secondary": "#595c5f",
    "body-tertiary": "#f8f9fa",
}

VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})


def _parse_alpha(raw: str | None) -> float:
    if not raw:
        return 1.0
    s = raw.strip()
    if s.endswith("%"):
        return max(0.0, min(1.0, float(s[:-1]) / 100.0))
    val = float(s)
    return max(0.0, min(1.0, val / 100.0 if val > 1.0 else val))


def _oklab_to_srgb(L: float, a: float, b: float) -> tuple[int, int, int]:
    """Convert CSS Color 4 OKLab ``(L, a, b)`` to clamped 8-bit sRGB ``(r, g, b)``."""
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b

    l3 = l_ ** 3
    m3 = m_ ** 3
    s3 = s_ ** 3

    lin_r = +4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3
    lin_g = -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3
    lin_b = -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3

    def _encode(c: float) -> int:
        c = max(0.0, min(1.0, c))
        v = 12.92 * c if c <= 0.0031308 else (1.055 * (c ** (1.0 / 2.4)) - 0.055)
        return max(0, min(255, round(v * 255.0)))

    return (_encode(lin_r), _encode(lin_g), _encode(lin_b))


def parse_color_rgba(spec: str) -> tuple[int, int, int, float] | None:
    """Resolve hex, rgb(a), hsl(a), oklch(), oklab(), CSS names, Tailwind/Bootstrap tokens to ``(r, g, b, a)``."""
    raw = spec.strip().lower()
    tw_slash_alpha: float | None = None

    if raw.startswith(("text-", "bg-")):
        token = raw.split("-", 1)[1]
        # Handle Tailwind opacity modifier: text-black/40 or bg-slate-900/80
        if "/" in token and not token.startswith("["):
            base_tok, _, alpha_tok = token.partition("/")
            if re.fullmatch(r"\d{1,3}", alpha_tok):
                tw_slash_alpha = max(0.0, min(1.0, int(alpha_tok) / 100.0))
                token = base_tok
            elif re.fullmatch(r"\[[\d.]+%?\]", alpha_tok):
                tw_slash_alpha = _parse_alpha(alpha_tok[1:-1])
                token = base_tok
        if token.startswith("[") and token.endswith("]"):
            raw = token[1:-1]
        elif token in TAILWIND_PALETTE:
            raw = TAILWIND_PALETTE[token]
        elif token in BOOTSTRAP_PALETTE:
            raw = BOOTSTRAP_PALETTE[token]
    elif raw in TAILWIND_PALETTE:
        raw = TAILWIND_PALETTE[raw]
    elif raw in BOOTSTRAP_PALETTE:
        raw = BOOTSTRAP_PALETTE[raw]
    elif raw in NAMED_COLORS:
        raw = NAMED_COLORS[raw]

    alpha = 1.0
    rgb: tuple[int, int, int] | None = None

    # Hex #rgb, #rgba, #rrggbb, #rrggbbaa
    hex_m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})", raw)
    if hex_m:
        h = hex_m.group(1)
        if len(h) in {3, 4}:
            rgb = (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16))
            if len(h) == 4:
                alpha = int(h[3] * 2, 16) / 255.0
        else:
            rgb = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            if len(h) == 8:
                alpha = int(h[6:8], 16) / 255.0

    # rgb() / rgba()
    if rgb is None:
        rgb_m = re.fullmatch(
            r"rgba?\(\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})(?:\s*[,/]\s*([\d.]+%?))?\s*\)",
            raw,
        )
        if rgb_m:
            r, g, b = (int(rgb_m.group(1)), int(rgb_m.group(2)), int(rgb_m.group(3)))
            if max(r, g, b) <= 255:
                rgb = (r, g, b)
                alpha = _parse_alpha(rgb_m.group(4))

    # hsl() / hsla()
    if rgb is None:
        hsl_m = re.fullmatch(
            r"hsla?\(\s*(-?\d+(?:\.\d+)?)(?:deg)?\s*[,\s]\s*(\d+(?:\.\d+)?)%\s*[,\s]\s*(\d+(?:\.\d+)?)%(?:\s*[,/]\s*([\d.]+%?))?\s*\)",
            raw,
        )
        if hsl_m:
            h_val = (float(hsl_m.group(1)) % 360.0) / 360.0
            s_val = min(100.0, float(hsl_m.group(2))) / 100.0
            l_val = min(100.0, float(hsl_m.group(3))) / 100.0
            r_f, g_f, b_f = colorsys.hls_to_rgb(h_val, l_val, s_val)
            rgb = (round(r_f * 255), round(g_f * 255), round(b_f * 255))
            alpha = _parse_alpha(hsl_m.group(4))

    # CSS Color 4 oklch(L C H [/ alpha])
    if rgb is None:
        oklch_m = re.fullmatch(
            r"oklch\(\s*([\d.]+%?)\s+([\d.]+%?)\s+(-?[\d.]+)(?:deg|rad|turn)?(?:\s*/\s*([\d.]+%?))?\s*\)",
            raw,
        )
        if oklch_m:
            L_raw, C_raw, H_raw, a_raw = oklch_m.groups()
            L_val = float(L_raw[:-1]) / 100.0 if L_raw.endswith("%") else float(L_raw)
            C_val = float(C_raw[:-1]) * 0.004 if C_raw.endswith("%") else float(C_raw)
            H_rad = math.radians(float(H_raw))
            rgb = _oklab_to_srgb(L_val, C_val * math.cos(H_rad), C_val * math.sin(H_rad))
            alpha = _parse_alpha(a_raw)

    # CSS Color 4 oklab(L a b [/ alpha])
    if rgb is None:
        oklab_m = re.fullmatch(
            r"oklab\(\s*([\d.]+%?)\s+(-?[\d.]+%?)\s+(-?[\d.]+%?)(?:\s*/\s*([\d.]+%?))?\s*\)",
            raw,
        )
        if oklab_m:
            L_raw, a_raw, b_raw, al_raw = oklab_m.groups()
            L_val = float(L_raw[:-1]) / 100.0 if L_raw.endswith("%") else float(L_raw)
            a_val = float(a_raw[:-1]) * 0.004 if a_raw.endswith("%") else float(a_raw)
            b_val = float(b_raw[:-1]) * 0.004 if b_raw.endswith("%") else float(b_raw)
            rgb = _oklab_to_srgb(L_val, a_val, b_val)
            alpha = _parse_alpha(al_raw)

    if rgb is None:
        return None
    if tw_slash_alpha is not None:
        alpha *= tw_slash_alpha
    return (rgb[0], rgb[1], rgb[2], round(alpha, 4))


def parse_color(spec: str) -> tuple[int, int, int] | None:
    """Resolve a color spec to opaque ``(r, g, b)`` (backward-compatible helper)."""
    rgba = parse_color_rgba(spec)
    return (rgba[0], rgba[1], rgba[2]) if rgba is not None else None


def composite_over(fg_rgba: tuple[int, int, int, float], bg_rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Alpha-composite foreground RGBA over opaque background RGB."""
    a = max(0.0, min(1.0, fg_rgba[3]))
    return (
        round(fg_rgba[0] * a + bg_rgb[0] * (1.0 - a)),
        round(fg_rgba[1] * a + bg_rgb[1] * (1.0 - a)),
        round(fg_rgba[2] * a + bg_rgb[2] * (1.0 - a)),
    )


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Compute exact WCAG 2.1/2.2 relative luminance ``L`` in ``[0.0, 1.0]``."""
    channels = []
    for c in rgb:
        srgb = c / 255.0
        if srgb <= 0.04045:
            channels.append(srgb / 12.92)
        else:
            channels.append(((srgb + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_rgb: tuple[int, int, int], bg_rgb: tuple[int, int, int]) -> float:
    """Compute exact WCAG contrast ratio ``(L1 + 0.05) / (L2 + 0.05)``."""
    l1 = relative_luminance(fg_rgb)
    l2 = relative_luminance(bg_rgb)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def apca_contrast(fg_rgb: tuple[int, int, int], bg_rgb: tuple[int, int, int]) -> float:
    """Compute APCA (WCAG 3 draft SAPC 0.0.98G-4g) perceptual Lightness Contrast ``Lc``."""
    def _y(rgb: tuple[int, int, int]) -> float:
        r = (rgb[0] / 255.0) ** 2.4
        g = (rgb[1] / 255.0) ** 2.4
        b = (rgb[2] / 255.0) ** 2.4
        y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
        if y < 0.022:
            y += (0.022 - y) ** 1.414
        return y

    y_txt = _y(fg_rgb)
    y_bg = _y(bg_rgb)
    if abs(y_bg - y_txt) < 0.0005:
        return 0.0
    if y_bg > y_txt:
        sapc = ((y_bg ** 0.56) - (y_txt ** 0.57)) * 1.14
        lc = 0.0 if sapc < 0.1 else (sapc - 0.027) * 100.0
    else:
        sapc = ((y_bg ** 0.65) - (y_txt ** 0.62)) * 1.14
        lc = 0.0 if sapc > -0.1 else (sapc + 0.027) * 100.0
    return round(lc, 1)


def evaluate_contrast(fg: str, bg: str) -> dict[str, Any]:
    """Evaluate a foreground/background color pair against WCAG 2.2 AA/AAA and APCA Lc."""
    fg_rgba = parse_color_rgba(fg)
    bg_rgba = parse_color_rgba(bg)
    if fg_rgba is None or bg_rgba is None:
        return {
            "valid": False,
            "error": f"Unable to parse color pair: fg={fg!r}, bg={bg!r}",
        }
    # Composite semi-transparent background over white backdrop, then foreground over effective background
    eff_bg = composite_over(bg_rgba, (255, 255, 255)) if bg_rgba[3] < 1.0 else (bg_rgba[0], bg_rgba[1], bg_rgba[2])
    eff_fg = composite_over(fg_rgba, eff_bg) if fg_rgba[3] < 1.0 else (fg_rgba[0], fg_rgba[1], fg_rgba[2])

    ratio = round(contrast_ratio(eff_fg, eff_bg), 2)
    lc = apca_contrast(eff_fg, eff_bg)
    return {
        "valid": True,
        "fg": fg,
        "bg": bg,
        "fg_hex": f"#{eff_fg[0]:02x}{eff_fg[1]:02x}{eff_fg[2]:02x}",
        "bg_hex": f"#{eff_bg[0]:02x}{eff_bg[1]:02x}{eff_bg[2]:02x}",
        "fg_alpha": fg_rgba[3],
        "bg_alpha": bg_rgba[3],
        "ratio": ratio,
        "aa_normal": ratio >= 4.5,
        "aa_large": ratio >= 3.0,
        "aaa_normal": ratio >= 7.0,
        "aaa_large": ratio >= 4.5,
        "apca_lc": lc,
        "apca_body_pass": abs(lc) >= 60.0,
        "apca_large_pass": abs(lc) >= 45.0,
    }


def _split_variant(cls: str) -> tuple[str, str]:
    if ":" not in cls:
        return "", cls
    # Split outside [...]
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in cls:
        if ch == "[":
            depth += 1
            buf.append(ch)
        elif ch == "]":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == ":" and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    return ":".join(parts), "".join(buf)


def _check_utility_contrast(
    classes: list[str], rel_file: str, line_no: int, wcag_level: str, findings: list[dict[str, Any]]
) -> None:
    """Evaluate foreground/background utility pairs per variant scope (base, dark:, hover:, ...)."""
    bold_classes = {"font-bold", "font-semibold", "font-extrabold", "font-black", "fw-bold", "fw-semibold"}
    large_normal_classes = {
        "text-2xl", "text-3xl", "text-4xl", "text-5xl", "text-6xl", "text-7xl", "text-8xl", "text-9xl",
        "fs-1", "fs-2", "fs-3", "h1", "h2", "h3", "display-1", "display-2", "display-3", "display-4",
    }
    large_if_bold_classes = {"text-xl", "fs-4", "h4"}

    by_variant: dict[str, dict[str, Any]] = defaultdict(lambda: {"fg": None, "bg": None, "bold": False, "large": False, "large_bold": False})

    for cls in classes:
        variant, util = _split_variant(cls)
        bucket = by_variant[variant]
        if util in bold_classes:
            bucket["bold"] = True
        if util in large_normal_classes:
            bucket["large"] = True
        if util in large_if_bold_classes:
            bucket["large_bold"] = True
        if util.startswith("text-") and parse_color_rgba(util) is not None:
            bucket["fg"] = (cls, util)
        elif util.startswith("bg-") and parse_color_rgba(util) is not None:
            bucket["bg"] = (cls, util)

    base_bold = by_variant[""]["bold"]
    base_large = by_variant[""]["large"]
    base_large_bold = by_variant[""]["large_bold"]

    for variant, bucket in by_variant.items():
        if not bucket["fg"] or not bucket["bg"]:
            continue
        fg_orig, fg_util = bucket["fg"]
        bg_orig, bg_util = bucket["bg"]
        is_bold = bucket["bold"] or base_bold
        is_large = bucket["large"] or base_large or ((bucket["large_bold"] or base_large_bold) and is_bold)
        res = evaluate_contrast(fg_util, bg_util)
        if res.get("valid"):
            min_req = (4.5 if is_large else 7.0) if wcag_level == "AAA" else (3.0 if is_large else 4.5)
            if res["ratio"] < min_req:
                scope_label = f" ({variant}:)" if variant else ""
                findings.append(
                    {
                        "rule_id": "a11y-low-color-contrast",
                        "severity": "high" if res["ratio"] < 3.0 else "medium",
                        "category": "a11y",
                        "file": rel_file,
                        "line": line_no,
                        "message": (
                            f"Low WCAG {wcag_level} contrast{scope_label} {res['ratio']}:1 (APCA Lc {res['apca_lc']}) "
                            f"for '{fg_orig}' ({res['fg_hex']}) on '{bg_orig}' ({res['bg_hex']}) (minimum {min_req}:1)."
                        ),
                        "remediation": f"Increase foreground/background luminance contrast to at least {min_req}:1.",
                        "contrast": res,
                    }
                )


class _A11yDOMAuditor(HTMLParser):
    def __init__(self, rel_file: str, wcag_level: str, findings: list[dict[str, Any]]) -> None:
        super().__init__(convert_charrefs=True)
        self.rel_file = rel_file
        self.wcag_level = wcag_level
        self.findings = findings
        self.stack: list[dict[str, Any]] = []
        self.heading_levels: list[tuple[int, int]] = []
        self.has_html_tag = False
        self.has_html_lang = False
        self.has_main = False
        self.label_for_ids: set[str] = set()
        self.inputs_needing_labels: list[tuple[str, str | None, int]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag.lower(), attrs, self_closing=(tag.lower() in VOID_TAGS))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag.lower(), attrs, self_closing=True)

    def _open(self, tag: str, attrs: list[tuple[str, str | None]], self_closing: bool) -> None:
        line_no, _ = self.getpos()
        attrs_dict = {k.lower(): (v if v is not None else "") for k, v in attrs}
        raw_cls = attrs_dict.get("class") or attrs_dict.get("classname") or ""
        classes = [c for c in raw_cls.split() if c]

        # Utility color pair contrast check (base + variant scopes like dark:)
        if classes:
            _check_utility_contrast(classes, self.rel_file, line_no, self.wcag_level, self.findings)

        if tag == "html":
            self.has_html_tag = True
            if attrs_dict.get("lang", "").strip():
                self.has_html_lang = True

        if tag == "main" or attrs_dict.get("role") == "main":
            self.has_main = True

        if tag == "label" and attrs_dict.get("for"):
            self.label_for_ids.add(attrs_dict["for"])
        if tag == "label" and attrs_dict.get("htmlfor"):
            self.label_for_ids.add(attrs_dict["htmlfor"])

        # Viewport zoom lock (WCAG 1.4.4)
        if tag == "meta" and attrs_dict.get("name", "").lower() == "viewport":
            content = attrs_dict.get("content", "").lower()
            if re.search(r"user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*1(?:\.0+)?\b", content):
                self.findings.append(
                    {
                        "rule_id": "a11y-viewport-zoom-disabled",
                        "severity": "critical",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": "Viewport meta disables pinch-to-zoom ('user-scalable=no' or 'maximum-scale=1').",
                        "remediation": 'Use <meta name="viewport" content="width=device-width, initial-scale=1"> (WCAG 1.4.4).',
                    }
                )

        # Missing alt on <img>
        if tag == "img":
            if "alt" not in attrs_dict and attrs_dict.get("role") not in {"presentation", "none"} and attrs_dict.get("aria-hidden") != "true":
                self.findings.append(
                    {
                        "rule_id": "a11y-img-missing-alt",
                        "severity": "high",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": "<img> element is missing an 'alt' attribute.",
                        "remediation": 'Provide descriptive alt text, or alt="" for purely decorative images (WCAG 1.1.1).',
                    }
                )

        # Positive tabindex disrupts natural keyboard order
        if "tabindex" in attrs_dict:
            try:
                ti = int(attrs_dict["tabindex"])
                if ti > 0:
                    self.findings.append(
                        {
                            "rule_id": "a11y-positive-tabindex",
                            "severity": "medium",
                            "category": "a11y",
                            "file": self.rel_file,
                            "line": line_no,
                            "message": f"Positive tabindex=\"{ti}\" disrupts logical keyboard focus order.",
                            "remediation": 'Use tabindex="0" or "-1" and rely on semantic DOM order (WCAG 2.4.3).',
                        }
                    )
            except ValueError:
                pass

        # Clickable non-interactive elements
        if tag in {"div", "span", "p", "li"}:
            has_click = any(k in attrs_dict for k in ("onclick", "@click", "v-on:click", "on:click"))
            if has_click:
                has_role = attrs_dict.get("role") in {"button", "link", "menuitem", "tab", "checkbox", "option", "switch"}
                has_key = any(k in attrs_dict for k in ("onkeydown", "onkeyup", "onkeypress", "@keydown", "@keyup"))
                if not has_role or not has_key:
                    self.findings.append(
                        {
                            "rule_id": "a11y-clickable-non-interactive",
                            "severity": "high",
                            "category": "a11y",
                            "file": self.rel_file,
                            "line": line_no,
                            "message": f"Clickable <{tag}> lacks semantic role and keyboard event support.",
                            "remediation": "Replace with a native <button type=\"button\"> or add role=\"button\", tabindex=\"0\", and Enter/Space key handling.",
                        }
                    )

        # Unmuted autoplay media
        if tag in {"video", "audio"} and "autoplay" in attrs_dict and "muted" not in attrs_dict:
            self.findings.append(
                {
                    "rule_id": "a11y-autoplay-unmuted",
                    "severity": "medium",
                    "category": "a11y",
                    "file": self.rel_file,
                    "line": line_no,
                    "message": f"<{tag}> uses autoplay without 'muted', violating WCAG 1.4.2 audio control.",
                    "remediation": "Add 'muted' or require explicit user playback activation.",
                }
            )

        # Heading hierarchy
        if re.fullmatch(r"h[1-6]", tag):
            self.heading_levels.append((int(tag[1]), line_no))

        # Inputs / selects / textareas needing labels
        if tag in {"input", "select", "textarea"}:
            inp_type = attrs_dict.get("type", "text").lower()
            if inp_type not in {"hidden", "submit", "reset", "button", "image"}:
                inside_label = any(n["tag"] == "label" for n in self.stack)
                has_aria = bool(attrs_dict.get("aria-label") or attrs_dict.get("aria-labelledby") or attrs_dict.get("title"))
                if not inside_label and not has_aria:
                    self.inputs_needing_labels.append((tag, attrs_dict.get("id") or None, line_no))

        if not self_closing:
            has_accessible_name = bool(
                attrs_dict.get("aria-label") or attrs_dict.get("aria-labelledby") or attrs_dict.get("title")
            )
            self.stack.append(
                {
                    "tag": tag,
                    "line": line_no,
                    "has_accessible_name": has_accessible_name,
                    "has_text_or_alt": False,
                    "classes": set(classes),
                }
            )
        else:
            # Self-closing img with non-empty alt inside a button/link supplies accessible text
            if tag == "img" and attrs_dict.get("alt", "").strip():
                for node in reversed(self.stack):
                    if node["tag"] in {"button", "a"}:
                        node["has_text_or_alt"] = True
                        break

    def handle_data(self, data: str) -> None:
        if data.strip():
            for node in reversed(self.stack):
                node["has_text_or_alt"] = True

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx]["tag"] == tag:
                node = self.stack.pop(idx)
                if tag in {"button", "a"} and not node["has_accessible_name"] and not node["has_text_or_alt"]:
                    self.findings.append(
                        {
                            "rule_id": "a11y-empty-interactive-control",
                            "severity": "high",
                            "category": "a11y",
                            "file": self.rel_file,
                            "line": node["line"],
                            "message": f"<{tag}> control has no visible text, img alt, or aria-label (likely an unlabeled icon button/link).",
                            "remediation": f"Add aria-label=\"...\" or visually hidden text inside the <{tag}> (WCAG 4.1.2).",
                        }
                    )
                break

    def finalize(self) -> None:
        if self.has_html_tag and not self.has_html_lang:
            self.findings.append(
                {
                    "rule_id": "a11y-missing-html-lang",
                    "severity": "high",
                    "category": "a11y",
                    "file": self.rel_file,
                    "line": 1,
                    "message": "Document <html> element is missing a 'lang' attribute (WCAG 3.1.1).",
                    "remediation": 'Set <html lang="en"> (or the document primary language).',
                }
            )
        if self.has_html_tag and not self.has_main:
            self.findings.append(
                {
                    "rule_id": "a11y-missing-main-landmark",
                    "severity": "medium",
                    "category": "a11y",
                    "file": self.rel_file,
                    "line": 1,
                    "message": "Full HTML document lacks a <main> landmark region.",
                    "remediation": "Wrap the primary page content in a single <main> landmark.",
                }
            )

        prev_level = 0
        for level, line_no in self.heading_levels:
            if prev_level and level > prev_level + 1:
                self.findings.append(
                    {
                        "rule_id": "a11y-heading-level-skip",
                        "severity": "medium",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"Heading hierarchy skips from <h{prev_level}> to <h{level}>.",
                        "remediation": "Maintain sequential heading levels and style visual size via CSS classes.",
                    }
                )
            prev_level = level

        for tag, elem_id, line_no in self.inputs_needing_labels:
            if not elem_id or elem_id not in self.label_for_ids:
                self.findings.append(
                    {
                        "rule_id": "a11y-form-control-unlabeled",
                        "severity": "high",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"Form <{tag}> has no associated <label for=\"...\"> or aria-label.",
                        "remediation": "Associate a visible <label for=\"id\"> or provide aria-label / aria-labelledby (WCAG 1.3.1 / 3.3.2).",
                    }
                )


def audit_a11y_project(project_root: Path, wcag_level: str | None = None) -> dict[str, Any]:
    """Run static WCAG 2.2 accessibility and utility contrast checks across ``project_root``."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    level = (wcag_level or cfg.get("accessibility", {}).get("wcag_level", "AA")).upper()
    if level not in {"AA", "AAA"}:
        level = "AA"

    findings: list[dict[str, Any]] = []
    files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)
    for tf in files:
        text = safe_read_text(tf)
        rel = tf.relative_to(root).as_posix() if root.is_dir() else tf.name
        normalized = mask_jsx_expressions(text, suffix=tf.suffix)
        parser = _A11yDOMAuditor(rel, level, findings)
        try:
            parser.feed(normalized)
            parser.close()
            parser.finalize()
        except Exception:
            continue

    findings = filter_findings(findings, root, cfg)
    sev_counts = Counter(f["severity"] for f in findings)
    return {
        "project_root": str(root),
        "wcag_level": level,
        "files_scanned": len(files),
        "total_findings": len(findings),
        "severity_counts": dict(sev_counts),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WCAG 2.2 + APCA color contrast calculator and static a11y scanner.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or file to audit.")
    parser.add_argument("--fg", help="Foreground color (hex, rgb, hsl, oklch, oklab, CSS name, Tailwind or Bootstrap token).")
    parser.add_argument("--bg", help="Background color (hex, rgb, hsl, oklch, oklab, CSS name, Tailwind or Bootstrap token).")
    parser.add_argument("--level", choices=["AA", "AAA"], help="WCAG conformance target (default from ui.yaml or AA).")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    if args.fg and args.bg:
        res = evaluate_contrast(args.fg, args.bg)
        if args.json:
            json.dump(res, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            if not res.get("valid"):
                print(f"x {res.get('error')}", file=sys.stderr)
                return 1
            print(
                f"WCAG Contrast ({res['fg_hex']} on {res['bg_hex']}): {res['ratio']}:1 (APCA Lc {res['apca_lc']}) | "
                f"AA Normal={'PASS' if res['aa_normal'] else 'FAIL'}, "
                f"AA Large={'PASS' if res['aa_large'] else 'FAIL'}, "
                f"AAA Normal={'PASS' if res['aaa_normal'] else 'FAIL'}"
            )
        return 0 if res.get("valid") else 1

    result = audit_a11y_project(Path(args.path), wcag_level=args.level)
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"WCAG {result['wcag_level']} Accessibility Audit: {result['files_scanned']} file(s), {result['total_findings']} finding(s)")
        for f in result["findings"][:40]:
            print(f"  [{f['severity'].upper():<8}] {f['file']}:{f['line']} {f['rule_id']}: {f['message']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
