#!/usr/bin/env python3
"""Dedicated Tailwind CSS v3 & v4 static analyzer: conflicts, purge bugs, migration & coexistence."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from detect_ui_stack import detect_ui_stack
from runtime import filter_findings, iter_project_files, load_ui_config, safe_read_text

TEMPLATE_EXTS = frozenset(
    {
        ".html",
        ".htm",
        ".jsx",
        ".tsx",
        ".js",
        ".ts",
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
STYLE_EXTS = frozenset({".css", ".scss", ".sass"})

# Extract class/className string literals (double or single quoted)
_CLASS_ATTR_RE = re.compile(r"""\b(?:class|className)\s*=\s*(?:"([^"]+)"|'([^']+)'|\{\s*["']([^"']+)["']\s*\})""")
_CLASS_EXPR_RE = re.compile(r"""\b(?:class|className)\s*=\s*\{([^{}]{3,600})\}""")
_HELPER_CALL_RE = re.compile(r"""\b(?:clsx|cn|classNames|twMerge)\s*\(([^()]{1,600})\)""")
_STRING_LIT_RE = re.compile(r"""["']([^"'\n]{2,400})["']""")
_APPLY_RE = re.compile(r"@apply\s+([^;{}]+);")

# Dynamic class construction hazard (Tailwind JIT cannot scan runtime string interpolation)
_DYNAMIC_TW_TEMPLATE_RE = re.compile(
    r"""`[^`]*\b(?:bg|text|border|ring|fill|stroke|from|via|to|p|px|py|pt|pr|pb|pl|m|mx|my|mt|mr|mb|ml|w|h|size|gap|grid-cols|col-span)-\$\{[^}]+\}[^`]*`"""
)
_DYNAMIC_TW_CONCAT_RE = re.compile(
    r"""["'](?:bg|text|border|ring|p|px|py|m|mx|my|w|h|size|gap|grid-cols)-["']\s*\+"""
)

# Tailwind v3 -> v4 deprecated / renamed utilities
DEPRECATED_V3_TO_V4: dict[str, str] = {
    "flex-grow": "Use 'grow' (Tailwind v3/v4 standard).",
    "flex-grow-0": "Use 'grow-0'.",
    "flex-shrink": "Use 'shrink'.",
    "flex-shrink-0": "Use 'shrink-0'.",
    "overflow-ellipsis": "Use 'text-ellipsis'.",
    "overflow-clip": "Use 'text-clip' for text overflow clipping.",
    "decoration-slice": "Use 'box-decoration-slice'.",
    "decoration-clone": "Use 'box-decoration-clone'.",
}

V4_SCALE_RENAMES: dict[str, str] = {
    "shadow-sm": "In Tailwind v4, v3 'shadow-sm' was renamed to 'shadow-xs' (and 'shadow' -> 'shadow-sm').",
    "rounded-sm": "In Tailwind v4, v3 'rounded-sm' was renamed to 'rounded-xs' (and 'rounded' -> 'rounded-sm').",
    "blur-sm": "In Tailwind v4, v3 'blur-sm' was renamed to 'blur-xs'.",
    "backdrop-blur-sm": "In Tailwind v4, v3 'backdrop-blur-sm' was renamed to 'backdrop-blur-xs'.",
    "drop-shadow-sm": "In Tailwind v4, v3 'drop-shadow-sm' was renamed to 'drop-shadow-xs'.",
}

OPACITY_LEGACY_RE = re.compile(r"^(bg|text|border|divide|ring|placeholder)-opacity-(\d+)$")
GRADIENT_LEGACY_RE = re.compile(r"^bg-gradient-to-(t|tr|r|br|b|bl|l|tl)$")

# Tailwind + Bootstrap colliding class names when both loaded without isolation
BS_TW_COLLISIONS = frozenset(
    {
        "container",
        "collapse",
        "visible",
        "invisible",
        "table",
        "block",
        "shadow",
        "shadow-sm",
        "shadow-lg",
        "rounded",
        "border",
        "sr-only",
    }
)

BS_ONLY_UTILITIES = re.compile(
    r"^(?:d-(?:flex|block|none|grid|inline|inline-flex|sm-|md-|lg-|xl-)|"
    r"m[sebtlr]-[0-5]|p[sebtlr]-[0-5]|col-(?:sm|md|lg|xl|xxl)-\d+|btn-(?:primary|secondary|success|danger|warning|info|light|dark)|"
    r"form-control|form-select|navbar-expand-(?:sm|md|lg|xl|xxl))$"
)

TEXT_SIZES = frozenset(
    {"xs", "sm", "base", "lg", "xl", "2xl", "3xl", "4xl", "5xl", "6xl", "7xl", "8xl", "9xl"}
)
TEXT_ALIGNS = frozenset({"left", "center", "right", "justify", "start", "end"})
TEXT_WRAPS = frozenset({"wrap", "nowrap", "balance", "pretty"})
FONT_WEIGHTS = frozenset(
    {"thin", "extralight", "light", "normal", "medium", "semibold", "bold", "extrabold", "black"}
)
FONT_FAMILIES = frozenset({"sans", "serif", "mono"})
DISPLAY_CLASSES = frozenset(
    {
        "block",
        "inline-block",
        "inline",
        "flex",
        "inline-flex",
        "table",
        "inline-table",
        "grid",
        "inline-grid",
        "contents",
        "list-item",
        "hidden",
    }
)
POSITION_CLASSES = frozenset({"static", "fixed", "absolute", "relative", "sticky"})
VISIBILITY_CLASSES = frozenset({"visible", "invisible", "collapse"})
FLEX_DIRS = frozenset({"flex-row", "flex-row-reverse", "flex-col", "flex-col-reverse"})
FLEX_WRAPS = frozenset({"flex-wrap", "flex-wrap-reverse", "flex-nowrap"})
BORDER_STYLES = frozenset({"solid", "dashed", "dotted", "double", "hidden", "none"})
OBJECT_FITS = frozenset({"contain", "cover", "fill", "none", "scale-down"})
OBJECT_POSITIONS = frozenset(
    {"bottom", "center", "left", "left-bottom", "left-top", "right", "right-bottom", "right-top", "top"}
)


def _split_variant_and_utility(token: str, tw_prefix: str | None = None) -> tuple[str, str, str | None]:
    """Split ``md:hover:!p-4`` into ``('md:hover', 'p-4', 'leading')`` (or ``'trailing'`` / ``None``)."""
    important_style: str | None = None
    raw = token.strip()
    if raw.endswith("!"):
        important_style = "trailing"
        raw = raw[:-1]

    # Split on ':' outside square brackets [...]
    variants: list[str] = []
    buf: list[str] = []
    bracket_depth = 0
    for ch in raw:
        if ch == "[":
            bracket_depth += 1
            buf.append(ch)
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
            buf.append(ch)
        elif ch == ":" and bracket_depth == 0:
            variants.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    util = "".join(buf)

    # Strip Tailwind v4 prefix variant (e.g. prefix(tw) -> tw:flex -> variants=['tw'])
    if tw_prefix and variants and variants[0] == tw_prefix.rstrip("-:"):
        variants = variants[1:]

    if util.startswith("!"):
        important_style = "leading"
        util = util[1:]

    # Strip Tailwind v3 prefix (e.g. prefix: 'tw-' -> tw-p-4 -> p-4, -tw-m-2 -> -m-2)
    if tw_prefix:
        clean_v3 = tw_prefix if tw_prefix.endswith("-") else f"{tw_prefix}-"
        if util.startswith(clean_v3):
            util = util[len(clean_v3) :]
        elif util.startswith("-" + clean_v3):
            util = "-" + util[1 + len(clean_v3) :]

    return (":".join(variants), util, important_style)


def classify_utility_group(util: str) -> str | None:
    """Map a Tailwind utility to its mutually exclusive CSS property group (for conflict detection)."""
    u = util[1:] if util.startswith("-") else util

    if u in DISPLAY_CLASSES:
        return "display"
    if u in POSITION_CLASSES:
        return "position"
    if u in VISIBILITY_CLASSES:
        return "visibility"
    if u in FLEX_DIRS:
        return "flex-direction"
    if u in FLEX_WRAPS:
        return "flex-wrap"
    if u in {"italic", "not-italic"}:
        return "font-style"
    if u in {"underline", "overline", "line-through", "no-underline"}:
        return "text-decoration"
    if u in {"uppercase", "lowercase", "capitalize", "normal-case"}:
        return "text-transform"
    if u == "grow" or u.startswith("grow-"):
        return "flex-grow"
    if u == "shrink" or u.startswith("shrink-"):
        return "flex-shrink"

    if u.startswith("text-"):
        rest = u[5:]
        if rest in TEXT_SIZES or re.match(r"^\[(?:\d|clamp\(|calc\(|min\(|max\(|var\(--text)", rest):
            return "font-size"
        if rest in TEXT_ALIGNS:
            return "text-align"
        if rest in TEXT_WRAPS:
            return "text-wrap"
        if rest in {"ellipsis", "clip"}:
            return "text-overflow"
        if rest.startswith("shadow-"):
            return "text-shadow"
        return "text-color"

    if u.startswith("font-"):
        rest = u[5:]
        if rest in FONT_WEIGHTS:
            return "font-weight"
        if rest in FONT_FAMILIES:
            return "font-family"
        return None

    if u.startswith("bg-"):
        rest = u[3:]
        if rest in {"fixed", "local", "scroll"}:
            return "bg-attachment"
        if rest in {"auto", "cover", "contain"}:
            return "bg-size"
        if rest in {"repeat", "no-repeat", "repeat-x", "repeat-y", "repeat-round", "repeat-space"}:
            return "bg-repeat"
        if rest == "none" or rest.startswith(
            ("gradient-", "linear-", "radial-", "conic-", "[url(", "[linear-gradient(", "[radial-gradient(", "[conic-gradient(")
        ):
            return "bg-image"
        if rest.startswith(("clip-", "origin-", "position-", "blend-")):
            return None
        if rest in {"bottom", "center", "left", "left-bottom", "left-top", "right", "right-bottom", "right-top", "top"}:
            return "bg-position"
        return "bg-color"

    if u.startswith("border-"):
        rest = u[7:]
        if rest in BORDER_STYLES:
            return "border-style"
        if rest in {"collapse", "separate"}:
            return "border-collapse"
        if re.fullmatch(r"(?:\d+|\[\d+(?:\.\d+)?(?:px|rem|em)\])", rest):
            return "border-width"
        if not rest.startswith(("t-", "r-", "b-", "l-", "x-", "y-", "s-", "e-", "spacing-", "opacity-")):
            return "border-color"
        return None

    if u.startswith("object-"):
        rest = u[7:]
        if rest in OBJECT_FITS:
            return "object-fit"
        if rest in OBJECT_POSITIONS:
            return "object-position"
        return None

    for prefix, group in (
        ("p-", "padding"),
        ("px-", "padding-x"),
        ("py-", "padding-y"),
        ("pt-", "padding-top"),
        ("pr-", "padding-right"),
        ("pb-", "padding-bottom"),
        ("pl-", "padding-left"),
        ("ps-", "padding-start"),
        ("pe-", "padding-end"),
        ("m-", "margin"),
        ("mx-", "margin-x"),
        ("my-", "margin-y"),
        ("mt-", "margin-top"),
        ("mr-", "margin-right"),
        ("mb-", "margin-bottom"),
        ("ml-", "margin-left"),
        ("ms-", "margin-start"),
        ("me-", "margin-end"),
        ("size-", "size"),
        ("w-", "width"),
        ("h-", "height"),
        ("min-w-", "min-width"),
        ("max-w-", "max-width"),
        ("min-h-", "min-height"),
        ("max-h-", "max-height"),
        ("inset-", "inset"),
        ("aspect-", "aspect-ratio"),
        ("justify-", "justify-content"),
        ("items-", "align-items"),
        ("self-", "align-self"),
        ("content-", "align-content"),
        ("gap-", "gap"),
        ("gap-x-", "gap-x"),
        ("gap-y-", "gap-y"),
        ("grid-cols-", "grid-cols"),
        ("grid-rows-", "grid-rows"),
        ("col-span-", "col-span"),
        ("row-span-", "row-span"),
        ("z-", "z-index"),
        ("opacity-", "opacity"),
        ("cursor-", "cursor"),
        ("leading-", "line-height"),
        ("tracking-", "letter-spacing"),
        ("overflow-", "overflow"),
    ):
        if u.startswith(prefix):
            if prefix == "overflow-" and u.startswith(("overflow-x-", "overflow-y-")):
                return "overflow-x" if u.startswith("overflow-x-") else "overflow-y"
            if prefix == "inset-" and u.startswith(("inset-x-", "inset-y-")):
                return "inset-x" if u.startswith("inset-x-") else "inset-y"
            return group

    if u == "rounded" or (
        u.startswith("rounded-") and not u.startswith(("rounded-t", "rounded-r", "rounded-b", "rounded-l", "rounded-s", "rounded-e"))
    ):
        return "border-radius"

    return None


def _analyze_class_list(
    raw_classes: str,
    rel_file: str,
    line_no: int,
    tw_major: int,
    tw_prefix: str | None,
    coexistence_risk: bool,
    findings: list[dict[str, Any]],
    stats: dict[str, int],
) -> None:
    tokens = [t for t in raw_classes.split() if t and "{" not in t and "}" not in t and "$" not in t]
    if not tokens:
        return

    seen_exact: set[str] = set()
    by_variant_group: dict[tuple[str, str], list[str]] = defaultdict(list)
    has_focus_ring = any("ring" in t or "focus-visible:outline" in t for t in tokens)
    has_bs_util = False
    has_tw_util = False

    for tok in tokens:
        stats["total_tokens"] += 1
        if tok in seen_exact:
            findings.append(
                {
                    "rule_id": "tw-duplicate-class",
                    "severity": "low",
                    "category": "tailwind",
                    "file": rel_file,
                    "line": line_no,
                    "message": f"Duplicate class '{tok}' in class list.",
                    "remediation": f"Remove repeated '{tok}' from the class attribute.",
                }
            )
        seen_exact.add(tok)

        variant, util, important_style = _split_variant_and_utility(tok, tw_prefix=tw_prefix)

        if important_style:
            stats["important_modifiers"] += 1
            if tw_major >= 4 and important_style == "leading":
                fixed_tok = f"{variant + ':' if variant else ''}{util}!"
                findings.append(
                    {
                        "rule_id": "tw-v4-leading-important",
                        "severity": "medium",
                        "category": "tailwind",
                        "file": rel_file,
                        "line": line_no,
                        "message": f"Tailwind v3 leading important modifier '{tok}' should use trailing '!' in v4.",
                        "remediation": f"Rewrite '{tok}' as '{fixed_tok}' (Tailwind v4 trailing important syntax).",
                    }
                )
            else:
                findings.append(
                    {
                        "rule_id": "tw-important-modifier",
                        "severity": "low",
                        "category": "tailwind",
                        "file": rel_file,
                        "line": line_no,
                        "message": f"Important modifier used on '{tok}'.",
                        "remediation": "Resolve utility precedence cleanly via component props or @layer rather than '!' overrides.",
                    }
                )

        if "[" in util and "]" in util:
            stats["arbitrary_values"] += 1

        # v3 -> v4 deprecations
        if util in DEPRECATED_V3_TO_V4:
            findings.append(
                {
                    "rule_id": "tw-deprecated-utility",
                    "severity": "medium",
                    "category": "tailwind",
                    "file": rel_file,
                    "line": line_no,
                    "message": f"Deprecated Tailwind utility '{tok}'.",
                    "remediation": DEPRECATED_V3_TO_V4[util],
                }
            )

        if tw_major >= 4:
            grad_m = GRADIENT_LEGACY_RE.match(util)
            if grad_m:
                findings.append(
                    {
                        "rule_id": "tw-v4-deprecated-gradient",
                        "severity": "low",
                        "category": "tailwind",
                        "file": rel_file,
                        "line": line_no,
                        "message": f"Tailwind v3 gradient utility '{tok}' was replaced by 'bg-linear-to-{grad_m.group(1)}' in v4.",
                        "remediation": f"Replace '{util}' with 'bg-linear-to-{grad_m.group(1)}'.",
                    }
                )
            elif util in V4_SCALE_RENAMES:
                findings.append(
                    {
                        "rule_id": "tw-v4-scale-rename",
                        "severity": "info",
                        "category": "tailwind",
                        "file": rel_file,
                        "line": line_no,
                        "message": f"Tailwind v4 scale shift on '{tok}'.",
                        "remediation": V4_SCALE_RENAMES[util],
                    }
                )

        op_m = OPACITY_LEGACY_RE.match(util)
        if op_m:
            findings.append(
                {
                    "rule_id": "tw-legacy-opacity-utility",
                    "severity": "high" if tw_major >= 4 else "medium",
                    "category": "tailwind",
                    "file": rel_file,
                    "line": line_no,
                    "message": f"Legacy opacity utility '{tok}' was removed in Tailwind v4.",
                    "remediation": f"Use slash opacity modifier syntax (e.g. '{op_m.group(1)}-black/{op_m.group(2)}').",
                }
            )

        if util == "outline-none" and ("focus" in variant or not variant) and not has_focus_ring:
            findings.append(
                {
                    "rule_id": "tw-focus-outline-removed",
                    "severity": "high",
                    "category": "a11y",
                    "file": rel_file,
                    "line": line_no,
                    "message": f"'{tok}' removes keyboard focus outline without a visible focus-visible/ring replacement.",
                    "remediation": "Pair with 'focus-visible:ring-2 focus-visible:ring-offset-2' or use 'outline-hidden focus-visible:ring-2' in v4.",
                }
            )

        if BS_ONLY_UTILITIES.match(util):
            has_bs_util = True

        group = classify_utility_group(util)
        if group:
            has_tw_util = True
            by_variant_group[(variant, group)].append(tok)

        if coexistence_risk and not variant and util in BS_TW_COLLISIONS:
            findings.append(
                {
                    "rule_id": "tw-bootstrap-class-collision",
                    "severity": "high",
                    "category": "tailwind",
                    "file": rel_file,
                    "line": line_no,
                    "message": f"Class '{tok}' collides between Bootstrap and Tailwind CSS (no Tailwind prefix configured).",
                    "remediation": "Configure a Tailwind prefix (e.g. prefix(tw) in v4 or prefix: 'tw-' in v3) or disable Tailwind preflight.",
                }
            )

    if has_bs_util and has_tw_util:
        findings.append(
            {
                "rule_id": "tw-bootstrap-mixed-element",
                "severity": "medium",
                "category": "tailwind",
                "file": rel_file,
                "line": line_no,
                "message": "Element mixes Bootstrap and Tailwind utilities in the same class list.",
                "remediation": "Standardize the component on one styling system or isolate Tailwind with a dedicated prefix.",
            }
        )

    for (variant, group), items in by_variant_group.items():
        unique_items = list(dict.fromkeys(items))
        if len(unique_items) > 1:
            scope = f"'{variant}:'" if variant else "base"
            findings.append(
                {
                    "rule_id": "tw-conflicting-classes",
                    "severity": "high",
                    "category": "tailwind",
                    "file": rel_file,
                    "line": line_no,
                    "message": f"Conflicting Tailwind utilities for '{group}' in {scope} scope: {', '.join(unique_items)}.",
                    "remediation": f"Keep only the intended '{group}' utility or use tailwind-merge (twMerge) for dynamic overrides.",
                }
            )


def _audit_tailwind_config_and_css(
    root: Path, stack: dict[str, Any], cfg: dict[str, Any], findings: list[dict[str, Any]]
) -> None:
    tw = stack["tailwind"]
    tw_major = tw.get("major_version") or 3
    style_files = iter_project_files(root, STYLE_EXTS, config=cfg)

    for cf_name in tw.get("config_files", []):
        cf = root / cf_name
        text = safe_read_text(cf)
        if re.search(r"""["']\*\*/\*\.\{""", text) and "node_modules" not in text:
            findings.append(
                {
                    "rule_id": "tw-config-overbroad-content",
                    "severity": "medium",
                    "category": "tailwind",
                    "file": cf_name,
                    "line": 1,
                    "message": "Overly broad Tailwind content glob ('**/*.{...}') may scan node_modules and slow builds.",
                    "remediation": "Scope content paths to source directories (e.g. './src/**/*.{html,js,ts,jsx,tsx,vue}').",
                }
            )
        if tw_major >= 4 and tw.get("v4_css_import") and "@config" not in "".join(safe_read_text(p) for p in style_files):
            findings.append(
                {
                    "rule_id": "tw-v4-unlinked-js-config",
                    "severity": "medium",
                    "category": "tailwind",
                    "file": cf_name,
                    "line": 1,
                    "message": "Tailwind v4 CSS detected alongside legacy JS config without '@config' directive.",
                    "remediation": "Migrate theme tokens to CSS '@theme { ... }' or explicitly link the JS config with '@config'.",
                }
            )

    for sf in style_files:
        text = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        if tw_major >= 4:
            for m in re.finditer(r"@tailwind\s+(?:base|components|utilities)\s*;", text):
                line_no = text.count("\n", 0, m.start()) + 1
                findings.append(
                    {
                        "rule_id": "tw-v4-legacy-directive",
                        "severity": "high",
                        "category": "tailwind",
                        "file": rel,
                        "line": line_no,
                        "message": f"Legacy Tailwind v3 directive '{m.group(0)}' found in Tailwind v4 project.",
                        "remediation": "Replace '@tailwind base/components/utilities;' with '@import \"tailwindcss\";'.",
                    }
                )

        for m in _APPLY_RE.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            applied = m.group(1).strip().split()
            if len(applied) >= 12:
                findings.append(
                    {
                        "rule_id": "tw-bloated-apply",
                        "severity": "low",
                        "category": "tailwind",
                        "file": rel,
                        "line": line_no,
                        "message": f"@apply chains {len(applied)} utilities, reducing tree-shaking clarity.",
                        "remediation": "Extract a reusable UI component instead of long @apply macro chains.",
                    }
                )


def audit_tailwind_project(project_root: Path, stack: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run comprehensive Tailwind CSS v3 & v4 checks across ``project_root``."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    max_arb_ratio = float(cfg.get("thresholds", {}).get("max_arbitrary_tailwind_ratio", 0.25))
    stack_info = stack if stack is not None else detect_ui_stack(root)
    tw = stack_info["tailwind"]
    tw_major = tw.get("major_version") or 3
    tw_prefix = tw.get("prefix_value")
    coexistence_risk = bool(stack_info["framework_coexistence"]["collision_risk"])

    findings: list[dict[str, Any]] = []
    stats = {"total_tokens": 0, "arbitrary_values": 0, "important_modifiers": 0}

    if coexistence_risk:
        findings.append(
            {
                "rule_id": "tw-bootstrap-coexistence-unisolated",
                "severity": "high",
                "category": "tailwind",
                "file": tw["config_files"][0] if tw["config_files"] else "package.json",
                "line": 1,
                "message": "Both Tailwind CSS and Bootstrap are detected without Tailwind prefix or preflight isolation.",
                "remediation": "Set a Tailwind prefix or disable preflight (v3) / isolate layers (v4) to prevent cascade collisions.",
            }
        )

    _audit_tailwind_config_and_css(root, stack_info, cfg, findings)

    files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)
    for fpath in files:
        text = safe_read_text(fpath)
        rel = fpath.relative_to(root).as_posix() if root.is_dir() else fpath.name

        # Dynamic purge hazards
        for m in _DYNAMIC_TW_TEMPLATE_RE.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            findings.append(
                {
                    "rule_id": "tw-dynamic-class-purge-hazard",
                    "severity": "high",
                    "category": "tailwind",
                    "file": rel,
                    "line": line_no,
                    "message": f"Dynamically constructed Tailwind class '{m.group(0)[:70]}' will be purged in production builds.",
                    "remediation": "Map dynamic variants to complete static class strings (e.g. const tones = { red: 'bg-red-500' }).",
                }
            )
        for m in _DYNAMIC_TW_CONCAT_RE.finditer(text):
            line_no = text.count("\n", 0, m.start()) + 1
            findings.append(
                {
                    "rule_id": "tw-dynamic-class-purge-hazard",
                    "severity": "high",
                    "category": "tailwind",
                    "file": rel,
                    "line": line_no,
                    "message": f"String-concatenated Tailwind class '{m.group(0)}' cannot be extracted by Tailwind JIT.",
                    "remediation": "Use full literal Tailwind utility names in a lookup dictionary.",
                }
            )

        scanned_spans: list[tuple[int, int]] = []

        # class / className attributes
        for m in _CLASS_ATTR_RE.finditer(text):
            scanned_spans.append(m.span())
            raw_cls = m.group(1) or m.group(2) or m.group(3) or ""
            line_no = text.count("\n", 0, m.start()) + 1
            _analyze_class_list(raw_cls, rel, line_no, tw_major, tw_prefix, coexistence_risk, findings, stats)

        # Ternary / conditional JSX className={cond ? "a b" : "c d"} (skip already scanned spans & helper calls)
        for em in _CLASS_EXPR_RE.finditer(text):
            if any(s <= em.start() and em.end() <= e for s, e in scanned_spans):
                continue
            expr_body = em.group(1)
            if _HELPER_CALL_RE.search(expr_body):
                continue
            base_line = text.count("\n", 0, em.start()) + 1
            for sm in _STRING_LIT_RE.finditer(expr_body):
                raw_cls = sm.group(1)
                if " " in raw_cls:
                    _analyze_class_list(raw_cls, rel, base_line, tw_major, tw_prefix, coexistence_risk, findings, stats)

        # clsx / cn / twMerge helper strings
        for hm in _HELPER_CALL_RE.finditer(text):
            base_line = text.count("\n", 0, hm.start()) + 1
            for sm in _STRING_LIT_RE.finditer(hm.group(1)):
                raw_cls = sm.group(1)
                if " " in raw_cls:
                    _analyze_class_list(raw_cls, rel, base_line, tw_major, tw_prefix, coexistence_risk, findings, stats)

    # Arbitrary value ratio check
    arb_ratio = (stats["arbitrary_values"] / stats["total_tokens"]) if stats["total_tokens"] else 0.0
    if stats["arbitrary_values"] >= 5 and arb_ratio > max_arb_ratio:
        findings.append(
            {
                "rule_id": "tw-arbitrary-value-sprawl",
                "severity": "medium",
                "category": "tailwind",
                "file": tw["config_files"][0] if tw["config_files"] else "styles",
                "line": 1,
                "message": (
                    f"Arbitrary Tailwind values account for {arb_ratio:.0%} of classes "
                    f"({stats['arbitrary_values']}/{stats['total_tokens']}, threshold {max_arb_ratio:.0%})."
                ),
                "remediation": "Promote repeated arbitrary values into @theme tokens or tailwind.config theme.extend.",
            }
        )

    findings = filter_findings(findings, root, cfg)
    sev_counts = Counter(f["severity"] for f in findings)
    return {
        "project_root": str(root),
        "tailwind_detected": tw["detected"],
        "tailwind_major_version": tw_major if tw["detected"] else None,
        "files_scanned": len(files),
        "metrics": {
            **stats,
            "arbitrary_ratio": round(arb_ratio, 4),
        },
        "total_findings": len(findings),
        "severity_counts": dict(sev_counts),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Tailwind CSS v3 & v4 usage, conflicts, and migration.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or target file.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    result = audit_tailwind_project(Path(args.path))
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(
            f"Tailwind CSS Audit (detected={result['tailwind_detected']}, "
            f"v{result['tailwind_major_version'] or '?'}): {result['total_findings']} finding(s)"
        )
        for f in result["findings"][:40]:
            print(f"  [{f['severity'].upper():<8}] {f['file']}:{f['line']} {f['rule_id']}: {f['message']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
