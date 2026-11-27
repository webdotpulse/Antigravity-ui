#!/usr/bin/env python3
"""Deterministic UI component ergonomics, form UX, flex truncation & viewport-height auditor."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from audit_css import _strip_comments_preserve_lines
from detect_ui_stack import detect_ui_stack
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
STYLE_EXTS = frozenset({".css", ".scss", ".sass", ".less"})
VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})

_CSS_100VH_RE = re.compile(r"\b(?:min-|max-)?height\s*:\s*100vh\b", re.IGNORECASE)
_FLEX_CONTAINER_CLASSES = frozenset({"flex", "inline-flex", "d-flex", "d-inline-flex"})
_TRUNCATE_CLASSES = frozenset({"truncate", "text-truncate"})
_SCROLL_WRAPPER_CLASSES = frozenset({"overflow-x-auto", "overflow-auto", "overflow-x-scroll", "table-responsive"})


class _ComponentDOMAuditor(HTMLParser):
    """Inspect component ergonomics across buttons, forms, flex truncation, tables, and viewport units."""

    def __init__(self, rel_file: str, bootstrap_detected: bool, findings: list[dict[str, Any]]) -> None:
        super().__init__(convert_charrefs=True)
        self.rel_file = rel_file
        self.bootstrap_detected = bootstrap_detected
        self.findings = findings
        self.stack: list[dict[str, Any]] = []
        self.label_for_ids: set[str] = set()
        self.placeholder_only_inputs: list[tuple[str, str | None, int]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag.lower(), attrs, self_closing=(tag.lower() in VOID_TAGS))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag.lower(), attrs, self_closing=True)

    def _open(self, tag: str, attrs: list[tuple[str, str | None]], self_closing: bool) -> None:
        line_no, _ = self.getpos()
        attrs_dict = {k.lower(): (v if v is not None else "") for k, v in attrs}
        raw_cls = attrs_dict.get("class") or attrs_dict.get("classname") or ""
        classes = [c for c in raw_cls.split() if c]
        class_set = set(classes)
        parent = self.stack[-1] if self.stack else None

        if tag == "label":
            if attrs_dict.get("for"):
                self.label_for_ids.add(attrs_dict["for"])
            if attrs_dict.get("htmlfor"):
                self.label_for_ids.add(attrs_dict["htmlfor"])

        # 1. <button> inside <form> without explicit type="..." (defaults to submit)
        if tag == "button" and "type" not in attrs_dict:
            inside_form = any(node["tag"] == "form" for node in self.stack)
            if inside_form:
                self.findings.append(
                    {
                        "rule_id": "component-button-missing-type",
                        "severity": "medium",
                        "category": "style",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": "<button> inside <form> omits an explicit 'type' attribute (defaults to 'submit').",
                        "remediation": 'Specify type="button" for secondary/toggle actions or type="submit" for the primary form submit action.',
                    }
                )

        # 2. Flex child truncation without min-w-0
        has_truncate = bool(_TRUNCATE_CLASSES.intersection(class_set)) or (
            "overflow-hidden" in class_set and "text-ellipsis" in class_set
        )
        if has_truncate and parent and _FLEX_CONTAINER_CLASSES.intersection(parent["classes"]):
            if "min-w-0" not in class_set and "min-w-0" not in parent["classes"] and not any(
                c.startswith("w-") or c.startswith("max-w-") for c in classes
            ):
                self.findings.append(
                    {
                        "rule_id": "component-flex-truncate-no-min-w-0",
                        "severity": "medium",
                        "category": "responsive",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"Truncated <{tag}> inside a flex container lacks 'min-w-0' and may overflow instead of ellipsizing.",
                        "remediation": "Add 'min-w-0' (and 'flex-1' if growing) to the truncated flex child.",
                    }
                )

        # 3. Tailwind h-screen / min-h-screen (100vh) mobile address-bar trap
        vh_classes = [c for c in classes if c in {"h-screen", "min-h-screen", "vh-100", "min-vh-100"}]
        has_dvh_fallback = any(
            c in {"h-dvh", "min-h-dvh", "h-svh", "min-h-svh", "h-[100dvh]", "min-h-[100dvh]"} for c in classes
        )
        if vh_classes and not has_dvh_fallback:
            self.findings.append(
                {
                    "rule_id": "component-100vh-mobile-trap",
                    "severity": "low",
                    "category": "responsive",
                    "file": self.rel_file,
                    "line": line_no,
                    "message": f"Viewport class '{vh_classes[0]}' uses static 100vh, which can clip beneath mobile browser toolbars.",
                    "remediation": "Prefer dynamic viewport units ('min-h-dvh' / 'h-dvh' in Tailwind or 'min-height: 100dvh' in CSS).",
                }
            )

        # 4. Placeholder-only form input UX anti-pattern
        if tag in {"input", "textarea"} and attrs_dict.get("placeholder", "").strip():
            inp_type = attrs_dict.get("type", "text").lower()
            if inp_type not in {"hidden", "submit", "reset", "button", "image"}:
                inside_label = any(n["tag"] == "label" for n in self.stack)
                has_aria = bool(attrs_dict.get("aria-label") or attrs_dict.get("aria-labelledby") or attrs_dict.get("title"))
                if not inside_label and not has_aria:
                    self.placeholder_only_inputs.append((tag, attrs_dict.get("id") or None, line_no))

        # 5. Unwrapped non-Bootstrap <table> missing horizontal scroll wrapper
        if tag == "table" and not (self.bootstrap_detected and "table" in class_set):
            has_scroll_anc = any(
                bool(_SCROLL_WRAPPER_CLASSES.intersection(node["classes"]))
                or any(c.startswith("table-responsive-") for c in node["classes"])
                for node in self.stack
            )
            if not has_scroll_anc:
                self.findings.append(
                    {
                        "rule_id": "component-unwrapped-table",
                        "severity": "medium",
                        "category": "responsive",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": "<table> is not wrapped in a horizontal scroll container ('overflow-x-auto') and may overflow mobile viewports.",
                        "remediation": 'Wrap <table> inside <div class="overflow-x-auto"> (or a responsive card list on mobile).',
                    }
                )

        if not self_closing:
            self.stack.append({"tag": tag, "classes": class_set, "line": line_no})

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx]["tag"] == tag:
                self.stack.pop(idx)
                break

    def finalize(self) -> None:
        for tag, elem_id, line_no in self.placeholder_only_inputs:
            if not elem_id or elem_id not in self.label_for_ids:
                self.findings.append(
                    {
                        "rule_id": "component-placeholder-only-input",
                        "severity": "medium",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"<{tag}> relies on 'placeholder' text without a persistent visible <label>.",
                        "remediation": "Add a persistent <label for=\"...\"> so context remains visible while typing (WCAG 3.3.2).",
                    }
                )


def audit_components_project(project_root: Path, stack: dict[str, Any] | None = None) -> dict[str, Any]:
    """Audit UI component ergonomics, forms, flex truncation, tables, and mobile viewport traps."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    stack_info = stack if stack is not None else detect_ui_stack(root)
    bs_detected = bool(stack_info["bootstrap"]["detected"])

    findings: list[dict[str, Any]] = []
    template_files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)
    style_files = iter_project_files(root, STYLE_EXTS, config=cfg)

    for tf in template_files:
        text = safe_read_text(tf)
        rel = tf.relative_to(root).as_posix() if root.is_dir() else tf.name
        normalized = mask_jsx_expressions(text, suffix=tf.suffix)
        parser = _ComponentDOMAuditor(rel, bs_detected, findings)
        try:
            parser.feed(normalized)
            parser.close()
            parser.finalize()
        except Exception:
            continue

    # CSS 100vh without 100dvh/100svh fallback
    for sf in style_files:
        raw_text = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        is_prep = sf.suffix.lower() in {".scss", ".sass", ".less"}
        clean = _strip_comments_preserve_lines(raw_text, strip_line_comments=is_prep)
        for m in _CSS_100VH_RE.finditer(clean):
            window = clean[m.end() : min(len(clean), m.end() + 140)]
            if re.search(r"100[ds]vh\b", window, re.IGNORECASE):
                continue
            line_no = clean.count("\n", 0, m.start()) + 1
            findings.append(
                {
                    "rule_id": "component-100vh-mobile-trap",
                    "severity": "low",
                    "category": "responsive",
                    "file": rel,
                    "line": line_no,
                    "message": f"CSS '{m.group(0)}' without a '100dvh'/'100svh' fallback can clip behind mobile browser chrome.",
                    "remediation": "Follow '100vh' with '100dvh' (e.g. 'min-height: 100vh; min-height: 100dvh;').",
                }
            )

    findings = filter_findings(findings, root, cfg)
    sev_counts = Counter(f["severity"] for f in findings)
    return {
        "project_root": str(root),
        "templates_scanned": len(template_files),
        "stylesheets_scanned": len(style_files),
        "total_findings": len(findings),
        "severity_counts": dict(sev_counts),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit UI component ergonomics, forms, flex truncation, and viewport traps.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or target file.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    result = audit_components_project(Path(args.path))
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"UI Component Ergonomics Audit: {result['templates_scanned']} template(s), {result['total_findings']} finding(s)")
        for f in result["findings"][:40]:
            print(f"  [{f['severity'].upper():<8}] {f['file']}:{f['line']} {f['rule_id']}: {f['message']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
