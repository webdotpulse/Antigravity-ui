#!/usr/bin/env python3
"""Deterministic unified-diff patch generator for safe, mechanical UI/CSS/Tailwind/Bootstrap fixes."""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

from detect_ui_stack import detect_ui_stack
from runtime import iter_project_files, load_ui_config, safe_read_text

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
STYLE_EXTS = frozenset({".css", ".scss", ".sass", ".less"})

_CLASS_ATTR_RE = re.compile(r"""(\b(?:class|className)\s*=\s*)(["'])([^"']+)\2""")

_TW_EXACT_RENAMES: dict[str, str] = {
    "flex-grow": "grow",
    "flex-grow-0": "grow-0",
    "flex-shrink": "shrink",
    "flex-shrink-0": "shrink-0",
    "overflow-ellipsis": "text-ellipsis",
    "overflow-clip": "text-clip",
    "decoration-slice": "box-decoration-slice",
    "decoration-clone": "box-decoration-clone",
}

_BS4_EXACT_RENAMES: dict[str, str] = {
    "text-left": "text-start",
    "text-right": "text-end",
    "float-left": "float-start",
    "float-right": "float-end",
    "border-left": "border-start",
    "border-right": "border-end",
    "rounded-left": "rounded-start",
    "rounded-right": "rounded-end",
    "no-gutters": "g-0",
    "sr-only": "visually-hidden",
    "sr-only-focusable": "visually-hidden-focusable",
    "badge-pill": "rounded-pill",
    "font-italic": "fst-italic",
    "thead-dark": "table-dark",
    "thead-light": "table-light",
}

_BS4_DATA_ATTR_RE = re.compile(
    r"\bdata-(toggle|target|dismiss|ride|slide|slide-to|parent|placement|content|trigger|spy|offset)(?=\s*=)"
)
_BS4_SPACE_RE = re.compile(r"^([mp])([lr])-(?:(sm|md|lg|xl)-)?(\d+|auto)$")
_BS4_FW_RE = re.compile(r"^font-weight-(bold|bolder|semibold|normal|light|lighter)$")
_TW_GRAD_RE = re.compile(r"^bg-gradient-to-(t|tr|r|br|b|bl|l|tl)$")

_CSS_PROP_RENAMES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"(?<![a-zA-Z0-9-])word-wrap(\s*:)"), r"overflow-wrap\1", "word-wrap -> overflow-wrap"),
    (re.compile(r"(?<![a-zA-Z0-9-])page-break-before(\s*:)"), r"break-before\1", "page-break-before -> break-before"),
    (re.compile(r"(?<![a-zA-Z0-9-])page-break-after(\s*:)"), r"break-after\1", "page-break-after -> break-after"),
    (re.compile(r"(?<![a-zA-Z0-9-])page-break-inside(\s*:)"), r"break-inside\1", "page-break-inside -> break-inside"),
)


def _split_variant_token(token: str) -> tuple[str, str]:
    if ":" not in token:
        return "", token
    variants: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in token:
        if ch == "[":
            depth += 1
            buf.append(ch)
        elif ch == "]":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == ":" and depth == 0:
            variants.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    return ":".join(variants), "".join(buf)


def _rewrite_class_tokens(
    raw_classes: str,
    tw_detected: bool,
    tw_major: int,
    bs_v5: bool,
    changes: list[str],
) -> str:
    tokens = raw_classes.split()
    new_tokens: list[str] = []
    seen: set[str] = set()

    for tok in tokens:
        orig = tok
        if tw_detected:
            variant, util = _split_variant_token(tok)
            leading_imp = util.startswith("!")
            if leading_imp:
                util = util[1:]

            if util in _TW_EXACT_RENAMES:
                util = _TW_EXACT_RENAMES[util]
            elif tw_major >= 4:
                gm = _TW_GRAD_RE.match(util)
                if gm:
                    util = f"bg-linear-to-{gm.group(1)}"

            if leading_imp:
                if tw_major >= 4:
                    util = f"{util}!"
                else:
                    util = f"!{util}"
            tok = f"{variant}:{util}" if variant else util

        if bs_v5 and ":" not in tok:
            if tok in _BS4_EXACT_RENAMES:
                tok = _BS4_EXACT_RENAMES[tok]
            else:
                sm = _BS4_SPACE_RE.match(tok)
                if sm:
                    axis = "s" if sm.group(2) == "l" else "e"
                    bp = f"{sm.group(3)}-" if sm.group(3) else ""
                    tok = f"{sm.group(1)}{axis}-{bp}{sm.group(4)}"
                else:
                    fwm = _BS4_FW_RE.match(tok)
                    if fwm:
                        tok = f"fw-{fwm.group(1)}"

        if tok != orig:
            changes.append(f"{orig} -> {tok}")

        # Deduplicate exact repeated class names
        if tok in seen:
            changes.append(f"removed duplicate '{tok}'")
            continue
        seen.add(tok)
        new_tokens.append(tok)

    return " ".join(new_tokens)


def generate_ui_patch(project_root: Path, apply: bool = False) -> dict[str, Any]:
    """Compute (and optionally apply) safe mechanical UI/CSS/Tailwind/Bootstrap fixes."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    stack = detect_ui_stack(root)
    tw_detected = bool(stack["tailwind"]["detected"])
    tw_major = int(stack["tailwind"].get("major_version") or 3)
    bs_v5 = bool(stack["bootstrap"]["detected"] and (stack["bootstrap"].get("major_version") or 5) >= 5)

    template_files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)
    style_files = iter_project_files(root, STYLE_EXTS, config=cfg)

    diffs: list[str] = []
    file_summaries: list[dict[str, Any]] = []

    for tf in template_files:
        original = safe_read_text(tf)
        rel = tf.relative_to(root).as_posix() if root.is_dir() else tf.name
        changes: list[str] = []

        def _repl_cls(match: re.Match[str], _changes: list[str] = changes) -> str:
            prefix, quote, body = match.group(1), match.group(2), match.group(3)
            if "{" in body or "}" in body or "$" in body:
                return match.group(0)
            rewritten = _rewrite_class_tokens(body, tw_detected, tw_major, bs_v5, _changes)
            return f"{prefix}{quote}{rewritten}{quote}"

        updated = _CLASS_ATTR_RE.sub(_repl_cls, original)

        if bs_v5:
            def _repl_data(match: re.Match[str], _changes: list[str] = changes) -> str:
                old = match.group(0)
                new = f"data-bs-{match.group(1)}"
                _changes.append(f"{old} -> {new}")
                return new

            updated = _BS4_DATA_ATTR_RE.sub(_repl_data, updated)

        if updated != original:
            diff_lines = list(
                difflib.unified_diff(
                    original.splitlines(keepends=True),
                    updated.splitlines(keepends=True),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
            diffs.append("".join(diff_lines))
            file_summaries.append({"file": rel, "changes": changes})
            if apply:
                tf.write_text(updated, encoding="utf-8")

    for sf in style_files:
        original = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        updated = original
        changes = []
        for pattern, repl, desc in _CSS_PROP_RENAMES:
            updated, count = pattern.subn(repl, updated)
            if count:
                changes.append(f"{desc} ({count}x)")
        if updated != original:
            diff_lines = list(
                difflib.unified_diff(
                    original.splitlines(keepends=True),
                    updated.splitlines(keepends=True),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
            diffs.append("".join(diff_lines))
            file_summaries.append({"file": rel, "changes": changes})
            if apply:
                sf.write_text(updated, encoding="utf-8")

    return {
        "project_root": str(root),
        "applied": apply,
        "files_modified": len(file_summaries),
        "total_changes": sum(len(x["changes"]) for x in file_summaries),
        "files": file_summaries,
        "diff": "".join(diffs),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate (dry-run) or apply safe mechanical UI/CSS/Tailwind/Bootstrap fixes.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or target file.")
    parser.add_argument("--out", help="Optional path to write unified diff patch file.")
    parser.add_argument("--apply", action="store_true", help="Write safe fixes directly to disk (off by default).")
    parser.add_argument("--json", action="store_true", help="Output JSON summary (including diff).")
    args = parser.parse_args(argv)

    result = generate_ui_patch(Path(args.path), apply=args.apply)
    if args.out and result["diff"]:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(result["diff"], encoding="utf-8")

    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        if result["diff"]:
            sys.stdout.write(result["diff"])
            if not result["diff"].endswith("\n"):
                sys.stdout.write("\n")
        else:
            print("No mechanical UI autofixes needed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
