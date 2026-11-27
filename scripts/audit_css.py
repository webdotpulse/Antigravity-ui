#!/usr/bin/env python3
"""Deterministic CSS / SCSS / inline style architecture and quality auditor."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from runtime import filter_findings, iter_project_files, load_ui_config, safe_read_text

STYLE_EXTS = frozenset({".css", ".scss", ".sass", ".less"})
TEMPLATE_EXTS = frozenset(
    {".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte", ".astro", ".blade.php", ".jinja", ".jinja2", ".twig", ".erb"}
)

DEPRECATED_PROPERTIES: dict[str, str] = {
    "clip": "Use 'clip-path' instead of deprecated 'clip'.",
    "word-wrap": "Use standard 'overflow-wrap' instead of legacy 'word-wrap'.",
    "page-break-before": "Use modern 'break-before'.",
    "page-break-after": "Use modern 'break-after'.",
    "page-break-inside": "Use modern 'break-inside'.",
    "-webkit-overflow-scrolling": "Deprecated iOS momentum scrolling property; remove for modern browsers.",
}

_ID_SEL_RE = re.compile(r"#[a-zA-Z_-][a-zA-Z0-9_-]*")
_CLASS_ATTR_PSEUDO_RE = re.compile(
    r"\.[a-zA-Z_-][a-zA-Z0-9_-]*|\[[^\]]+\]|(?<!:):[a-zA-Z-]+(?:\([^)]*\))?"
)
_PSEUDO_ELEM_RE = re.compile(r"::[a-zA-Z-]+")
_TYPE_SEL_RE = re.compile(r"(?:^|[\s>+~])([a-zA-Z][a-zA-Z0-9-]*)")
_INLINE_STYLE_HTML_RE = re.compile(r"""\sstyle\s*=\s*(?:"[^"]+"|'[^']+'|\{\{[\s\S]*?\}\})""")


def _strip_comments_preserve_lines(text: str, strip_line_comments: bool = False) -> str:
    """Strip ``/* ... */`` (and ``//`` in SCSS/Sass/Less) outside quotes while preserving lines."""
    out: list[str] = []
    i = 0
    n = len(text)
    quote: str | None = None

    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue

        if ch in {'"', "'"}:
            quote = ch
            out.append(ch)
            i += 1
            continue

        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end == -1:
                out.append("\n" * text[i:].count("\n"))
                break
            out.append("\n" * text[i : end + 2].count("\n"))
            i = end + 2
            continue

        if strip_line_comments and ch == "/" and i + 1 < n and text[i + 1] == "/":
            # Avoid stripping URL schemes like url(https://...)
            prev_char = text[i - 1] if i > 0 else ""
            if prev_char != ":":
                nl = text.find("\n", i + 2)
                if nl == -1:
                    break
                out.append("\n")
                i = nl + 1
                continue

        out.append(ch)
        i += 1

    return "".join(out)


def _count_unquoted_braces(clean_text: str) -> tuple[int, int]:
    """Count ``{`` and ``}`` outside quoted strings so ``content: '{'`` is ignored."""
    open_b = 0
    close_b = 0
    i = 0
    n = len(clean_text)
    quote: str | None = None
    while i < n:
        ch = clean_text[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in {'"', "'"}:
            quote = ch
        elif ch == "{":
            open_b += 1
        elif ch == "}":
            close_b += 1
        i += 1
    return open_b, close_b


def compute_specificity(selector: str) -> tuple[int, int, int]:
    """Compute approximate W3C CSS specificity ``(ids, classes_attrs_pseudos, elements)``."""
    sel = selector.strip()
    # Ignore :where(...) (zero specificity)
    sel = re.sub(r":where\([^)]*\)", "", sel)
    # Strip ::pseudo-elements first and count them as elements
    pseudo_elems = _PSEUDO_ELEM_RE.findall(sel)
    sel_no_pe = _PSEUDO_ELEM_RE.sub("", sel)

    ids = len(_ID_SEL_RE.findall(sel_no_pe))
    sel_no_id = _ID_SEL_RE.sub("", sel_no_pe)

    classes = len(_CLASS_ATTR_PSEUDO_RE.findall(sel_no_id))
    sel_no_cls = _CLASS_ATTR_PSEUDO_RE.sub(" ", sel_no_id)

    types = len(_TYPE_SEL_RE.findall(sel_no_cls)) + len(pseudo_elems)
    return (ids, classes, types)


def specificity_weight(spec: tuple[int, int, int]) -> int:
    return spec[0] * 100 + spec[1] * 10 + spec[2]


def _extract_css_blocks(clean_text: str) -> list[dict[str, Any]]:
    """Extract top-level and nested rule blocks with accurate headers and line numbers."""
    blocks: list[dict[str, Any]] = []
    stack: list[dict[str, Any]] = []
    buf_start = 0
    i = 0
    n = len(clean_text)

    while i < n:
        ch = clean_text[i]
        if ch in {'"', "'"}:
            quote = ch
            i += 1
            while i < n and clean_text[i] != quote:
                if clean_text[i] == "\\":
                    i += 1
                i += 1
            i += 1
            continue
        # Skip SCSS interpolation #{...} so it is not parsed as a nested rule block
        if ch == "#" and i + 1 < n and clean_text[i + 1] == "{":
            close = clean_text.find("}", i + 2)
            i = (close + 1) if close != -1 else (i + 2)
            continue
        if ch == "{":
            raw_header = clean_text[buf_start:i]
            header = raw_header.strip()
            leading_ws = len(raw_header) - len(raw_header.lstrip())
            line_no = clean_text.count("\n", 0, buf_start + leading_ws) + 1
            stack.append({"header": header, "start": i + 1, "line": line_no, "depth": len(stack) + 1})
            buf_start = i + 1
        elif ch == "}":
            if stack:
                frame = stack.pop()
                body = clean_text[frame["start"] : i]
                blocks.append(
                    {
                        "header": frame["header"],
                        "body": body,
                        "line": frame["line"],
                        "depth": frame["depth"],
                    }
                )
            buf_start = i + 1
        elif ch == ";":
            # Reset header buffer after every statement/declaration (both top-level and nested)
            buf_start = i + 1
        i += 1

    return blocks


def _strip_nested_blocks(body: str) -> str:
    """Remove inner nested ``selector { ... }`` rules so only direct declarations remain."""
    out: list[str] = []
    i = 0
    n = len(body)
    depth = 0
    quote: str | None = None

    while i < n:
        ch = body[i]
        if quote:
            if depth == 0:
                out.append(ch)
            if ch == "\\" and i + 1 < n:
                if depth == 0:
                    out.append(body[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue

        if ch in {'"', "'"}:
            quote = ch
            if depth == 0:
                out.append(ch)
            i += 1
            continue

        if ch == "#" and i + 1 < n and body[i + 1] == "{":
            close = body.find("}", i + 2)
            if close != -1:
                if depth == 0:
                    out.append(body[i : close + 1])
                i = close + 1
                continue

        if ch == "{":
            if depth == 0:
                # Trim the selector header preceding this nested block back to the last ';'
                joined = "".join(out)
                last_semi = joined.rfind(";")
                out = [joined[: last_semi + 1]] if last_semi != -1 else []
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
        i += 1

    return "".join(out)


def _has_visible_focus_replacement(decls: list[tuple[str, str]]) -> bool:
    """Return True if declarations specify a non-zero visible focus ring replacement."""
    for prop, val in decls:
        low = val.lower().strip()
        if prop == "box-shadow" and not re.match(r"^(?:none|0(?:\s+0)*)\b", low):
            return True
        if prop in {"border", "border-color", "border-width", "outline-color"} and not re.match(
            r"^(?:none|0(?:px)?|transparent)\b", low
        ):
            return True
        if prop == "outline" and not re.match(r"^(?:none|0)\b", low):
            return True
    return False


def audit_css_project(project_root: Path) -> dict[str, Any]:
    """Audit CSS, SCSS, and inline styles across ``project_root``."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    max_imp = int(cfg.get("thresholds", {}).get("max_important_per_file", 3))
    max_spec = int(cfg.get("thresholds", {}).get("max_specificity_score", 40))

    style_files = iter_project_files(root, STYLE_EXTS, config=cfg)
    template_files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)

    findings: list[dict[str, Any]] = []
    defined_vars: dict[str, tuple[str, int]] = {}
    used_vars: list[tuple[str, str, int, bool]] = []
    first_animated_file: str | None = None
    has_reduced_motion = False
    total_important = 0
    total_rules = 0
    max_seen_specificity = 0

    for sf in style_files:
        raw = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        is_preprocessor = sf.suffix.lower() in {".scss", ".sass", ".less"}
        clean = _strip_comments_preserve_lines(raw, strip_line_comments=is_preprocessor)

        # Unbalanced braces check (outside quotes)
        open_b, close_b = _count_unquoted_braces(clean)
        if open_b != close_b:
            findings.append(
                {
                    "rule_id": "css-unbalanced-braces",
                    "severity": "critical",
                    "category": "style",
                    "file": rel,
                    "line": 1,
                    "message": f"Unbalanced CSS braces detected ({open_b} '{{' vs {close_b} '}}').",
                    "remediation": "Fix mismatched braces so rules below do not silently fail to parse.",
                }
            )

        # @import waterfall inside CSS (not SCSS partials, and excluding @import "tailwindcss")
        if sf.suffix.lower() == ".css":
            for m in re.finditer(r"""@import\s+(?:url\()?["']([^"']+)["']""", clean):
                target = m.group(1)
                if target.startswith("tailwindcss"):
                    continue
                line_no = clean.count("\n", 0, m.start()) + 1
                findings.append(
                    {
                        "rule_id": "css-import-waterfall",
                        "severity": "medium",
                        "category": "style",
                        "file": rel,
                        "line": line_no,
                        "message": f"Runtime CSS @import '{target}' creates render-blocking request waterfalls.",
                        "remediation": "Replace runtime CSS @import with bundler imports or <link rel=\"stylesheet\">.",
                    }
                )

        if re.search(r"prefers-reduced-motion", clean):
            has_reduced_motion = True

        # Track custom properties defined and used (recording whether a fallback is provided)
        for m in re.finditer(r"(?<![A-Za-z0-9_-])(--[a-zA-Z][a-zA-Z0-9_-]*)\s*:", clean):
            var_name = m.group(1)
            line_no = clean.count("\n", 0, m.start()) + 1
            defined_vars.setdefault(var_name, (rel, line_no))
        for m in re.finditer(r"var\(\s*(--[a-zA-Z][a-zA-Z0-9_-]*)\s*(,[^)]+)?\)", clean):
            var_name = m.group(1)
            has_fallback = bool(m.group(2) and m.group(2).strip(", "))
            line_no = clean.count("\n", 0, m.start()) + 1
            used_vars.append((var_name, rel, line_no, has_fallback))

        # Per-file !important count
        imp_matches = list(re.finditer(r"!\s*important\b", clean, re.IGNORECASE))
        total_important += len(imp_matches)
        if len(imp_matches) > max_imp:
            first_line = clean.count("\n", 0, imp_matches[0].start()) + 1
            findings.append(
                {
                    "rule_id": "css-important-overuse",
                    "severity": "high" if len(imp_matches) >= max_imp * 3 else "medium",
                    "category": "style",
                    "file": rel,
                    "line": first_line,
                    "message": f"File uses '!important' {len(imp_matches)} times (threshold: {max_imp}).",
                    "remediation": "Resolve cascade conflicts with CSS @layer, lower specificity, or design tokens instead of !important.",
                }
            )

        blocks = _extract_css_blocks(clean)
        seen_top_selectors: dict[str, int] = {}

        for blk in blocks:
            header = blk["header"]
            line_no = blk["line"]
            depth = blk["depth"]
            direct_body = _strip_nested_blocks(blk["body"])

            if not header:
                continue

            # Nesting depth warning (SCSS / CSS Nesting)
            if depth >= 5:
                findings.append(
                    {
                        "rule_id": "css-excessive-nesting",
                        "severity": "medium",
                        "category": "style",
                        "file": rel,
                        "line": line_no,
                        "message": f"Selector '{header[:60]}' is nested {depth} levels deep.",
                        "remediation": "Keep CSS/SCSS nesting to <= 3 levels to avoid brittle specificity and bloated output.",
                    }
                )

            is_at_rule = header.lstrip().startswith("@")
            if not is_at_rule:
                total_rules += 1
                # Duplicate top-level selector check
                norm_sel = re.sub(r"\s+", " ", header.strip())
                if depth == 1 and norm_sel not in {"*", ":root", "html", "body"}:
                    if norm_sel in seen_top_selectors:
                        findings.append(
                            {
                                "rule_id": "css-duplicate-selector",
                                "severity": "low",
                                "category": "style",
                                "file": rel,
                                "line": line_no,
                                "message": f"Duplicate selector '{norm_sel[:70]}' (previously defined on line {seen_top_selectors[norm_sel]}).",
                                "remediation": "Merge duplicate rules into a single declaration block to prevent cascade surprises.",
                            }
                        )
                    else:
                        seen_top_selectors[norm_sel] = line_no

                # Specificity checks per comma-separated selector
                for single_sel in header.split(","):
                    single_sel = single_sel.strip()
                    if not single_sel or single_sel.startswith(("@", "from", "to")) or re.fullmatch(r"\d+%", single_sel):
                        continue
                    spec = compute_specificity(single_sel)
                    weight = specificity_weight(spec)
                    max_seen_specificity = max(max_seen_specificity, weight)
                    if spec[0] >= 1:
                        findings.append(
                            {
                                "rule_id": "css-id-selector",
                                "severity": "medium",
                                "category": "style",
                                "file": rel,
                                "line": line_no,
                                "message": f"ID selector '{single_sel[:70]}' introduces high specificity {spec}.",
                                "remediation": "Prefer class selectors or data attributes for reusable styling.",
                            }
                        )
                    elif weight >= max_spec:
                        findings.append(
                            {
                                "rule_id": "css-high-specificity",
                                "severity": "medium",
                                "category": "style",
                                "file": rel,
                                "line": line_no,
                                "message": f"Selector '{single_sel[:70]}' has high specificity {spec} (score {weight} >= {max_spec}).",
                                "remediation": "Flatten compound selectors, use BEM/utility classes, or wrap base styles in :where() / @layer.",
                            }
                        )

            # Parse direct declarations
            parsed_decls: list[tuple[str, str]] = []
            for decl in direct_body.split(";"):
                decl_s = decl.strip()
                if not decl_s or ":" not in decl_s or decl_s.startswith("@"):
                    continue
                prop, _, val = decl_s.partition(":")
                prop = prop.strip().lower()
                val = val.strip()
                if not prop or prop.startswith(("--", "$")) or "{" in prop or " " in prop:
                    continue
                parsed_decls.append((prop, val))

            prop_counts: Counter[str] = Counter()
            focus_outline_stripped = False

            for prop, val in parsed_decls:
                prop_counts[prop] += 1

                if prop in DEPRECATED_PROPERTIES:
                    findings.append(
                        {
                            "rule_id": "css-deprecated-property",
                            "severity": "low",
                            "category": "style",
                            "file": rel,
                            "line": line_no,
                            "message": f"Deprecated CSS property '{prop}: {val[:40]}'.",
                            "remediation": DEPRECATED_PROPERTIES[prop],
                        }
                    )

                if prop in {"animation", "animation-name", "transition"} and val.lower() not in {"none", "0s"}:
                    if first_animated_file is None:
                        first_animated_file = rel

                if prop == "z-index":
                    zm = re.match(r"^(-?\d+)", val)
                    if zm and abs(int(zm.group(1))) >= 9999:
                        findings.append(
                            {
                                "rule_id": "css-magic-z-index",
                                "severity": "medium",
                                "category": "style",
                                "file": rel,
                                "line": line_no,
                                "message": f"Magic z-index value '{val}' indicates unmanaged stacking contexts.",
                                "remediation": "Use a bounded semantic z-index scale (e.g. dropdown: 100, modal: 200, toast: 300) via CSS tokens.",
                            }
                        )

                if prop == "font-size":
                    pm = re.match(r"^(\d+(?:\.\d+)?)px\b", val)
                    if pm and float(pm.group(1)) < 12:
                        findings.append(
                            {
                                "rule_id": "css-tiny-font-size",
                                "severity": "medium",
                                "category": "style",
                                "file": rel,
                                "line": line_no,
                                "message": f"Hardcoded tiny font-size '{val}' (< 12px) harms legibility.",
                                "remediation": "Use rem-based typography (at least 0.75rem / 12px for captions and 1rem for body text).",
                            }
                        )

                if (
                    (prop == "outline" and re.match(r"^(?:none|0)\b", val.lower()))
                    or (prop == "outline-style" and val.lower().startswith("none"))
                    or (prop == "outline-width" and re.match(r"^0(?:px|rem|em)?\b", val.lower()))
                ):
                    focus_outline_stripped = True

            if focus_outline_stripped and ":focus" in header.lower() and not _has_visible_focus_replacement(parsed_decls):
                findings.append(
                    {
                        "rule_id": "css-focus-outline-removed",
                        "severity": "high",
                        "category": "a11y",
                        "file": rel,
                        "line": line_no,
                        "message": f"Rule '{header[:60]}' removes focus outline without a visible replacement.",
                        "remediation": "Replace 'outline: none' with a clear ':focus-visible' outline or ring (WCAG 2.4.7).",
                    }
                )

            for prop, cnt in prop_counts.items():
                if cnt > 1 and prop not in {"background", "background-image", "display", "color", "width", "height"}:
                    findings.append(
                        {
                            "rule_id": "css-duplicate-property",
                            "severity": "low",
                            "category": "style",
                            "file": rel,
                            "line": line_no,
                            "message": f"Property '{prop}' declared {cnt} times in '{header[:50]}'.",
                            "remediation": "Remove redundant declarations so intent is unambiguous.",
                        }
                    )

    # Check for undefined custom properties (skip framework prefixes and var() calls with explicit fallback)
    framework_var_prefixes = ("--bs-", "--tw-", "--chakra-", "--mui-", "--radix-", "--sb-", "--font-", "--mantine-")
    seen_undef: set[tuple[str, str]] = set()
    for var_name, rel, line_no, has_fallback in used_vars:
        if has_fallback:
            continue
        if var_name not in defined_vars and not var_name.startswith(framework_var_prefixes):
            key = (rel, var_name)
            if key not in seen_undef:
                seen_undef.add(key)
                findings.append(
                    {
                        "rule_id": "css-undefined-custom-property",
                        "severity": "medium",
                        "category": "tokens",
                        "file": rel,
                        "line": line_no,
                        "message": f"CSS custom property 'var({var_name})' is referenced without a definition or fallback.",
                        "remediation": f"Define '{var_name}' in :root or provide a safe fallback value: var({var_name}, <fallback>).",
                    }
                )

    if first_animated_file and not has_reduced_motion:
        findings.append(
            {
                "rule_id": "css-missing-reduced-motion",
                "severity": "medium",
                "category": "a11y",
                "file": first_animated_file,
                "line": 1,
                "message": "Animations/transitions detected across stylesheets without any '@media (prefers-reduced-motion: reduce)' guard.",
                "remediation": "Add a prefers-reduced-motion media query to disable or shorten non-essential motion (WCAG 2.3.3).",
            }
        )

    # Inline style proliferation check across templates
    inline_style_total = 0
    for tf in template_files:
        text = safe_read_text(tf)
        rel = tf.relative_to(root).as_posix() if root.is_dir() else tf.name
        matches = list(_INLINE_STYLE_HTML_RE.finditer(text))
        inline_style_total += len(matches)
        if len(matches) >= 6:
            first_line = text.count("\n", 0, matches[0].start()) + 1
            findings.append(
                {
                    "rule_id": "style-inline-sprawl",
                    "severity": "medium",
                    "category": "style",
                    "file": rel,
                    "line": first_line,
                    "message": f"Template contains {len(matches)} inline 'style=' attributes.",
                    "remediation": "Move repeated inline styles into CSS classes, design tokens, or framework utilities.",
                }
            )

    findings = filter_findings(findings, root, cfg)
    sev_counts = Counter(f["severity"] for f in findings)
    return {
        "project_root": str(root),
        "files_scanned": len(style_files),
        "templates_checked_for_inline_styles": len(template_files),
        "metrics": {
            "total_rules": total_rules,
            "total_important": total_important,
            "max_specificity_score": max_seen_specificity,
            "defined_custom_properties": len(defined_vars),
            "inline_style_attributes": inline_style_total,
            "has_reduced_motion": has_reduced_motion,
        },
        "total_findings": len(findings),
        "severity_counts": dict(sev_counts),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit CSS, SCSS, cascade, specificity, and inline style hygiene.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or file.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    result = audit_css_project(Path(args.path))
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"CSS/Style Audit: {result['files_scanned']} stylesheet(s), {result['total_findings']} finding(s)")
        for f in result["findings"][:40]:
            print(f"  [{f['severity'].upper():<8}] {f['file']}:{f['line']} {f['rule_id']}: {f['message']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
