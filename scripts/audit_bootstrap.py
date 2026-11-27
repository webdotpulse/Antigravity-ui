#!/usr/bin/env python3
"""Dedicated Bootstrap 3 / 4 / 5 grid integrity, component, ARIA, migration, and SCSS auditor."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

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
STYLE_EXTS = frozenset({".scss", ".sass", ".css"})

# Bootstrap 4 -> 5 renamed or removed classes
BS4_TO_BS5_MAP: dict[str, str] = {
    "text-left": "Use 'text-start' in Bootstrap 5.",
    "text-right": "Use 'text-end' in Bootstrap 5.",
    "float-left": "Use 'float-start' in Bootstrap 5.",
    "float-right": "Use 'float-end' in Bootstrap 5.",
    "border-left": "Use 'border-start' in Bootstrap 5.",
    "border-right": "Use 'border-end' in Bootstrap 5.",
    "rounded-left": "Use 'rounded-start' in Bootstrap 5.",
    "rounded-right": "Use 'rounded-end' in Bootstrap 5.",
    "no-gutters": "Use 'g-0' in Bootstrap 5.",
    "sr-only": "Use 'visually-hidden' in Bootstrap 5.",
    "sr-only-focusable": "Use 'visually-hidden-focusable' in Bootstrap 5.",
    "btn-block": "Removed in Bootstrap 5; wrap button in a '.d-grid' container.",
    "form-group": "Removed in Bootstrap 5; use spacing utilities like 'mb-3'.",
    "form-row": "Removed in Bootstrap 5; use '.row' with gutter classes (e.g. 'row g-3').",
    "form-inline": "Removed in Bootstrap 5; use flex/grid utilities (e.g. 'row row-cols-lg-auto g-3 align-items-center').",
    "custom-control": "Replaced by '.form-check' in Bootstrap 5.",
    "custom-select": "Replaced by '.form-select' in Bootstrap 5.",
    "custom-checkbox": "Replaced by '.form-check' in Bootstrap 5.",
    "custom-radio": "Replaced by '.form-check' in Bootstrap 5.",
    "custom-switch": "Replaced by '.form-check .form-switch' in Bootstrap 5.",
    "custom-file": "Replaced by '.form-control' on <input type=\"file\"> in Bootstrap 5.",
    "input-group-append": "Removed in Bootstrap 5; place buttons/addons directly inside '.input-group'.",
    "input-group-prepend": "Removed in Bootstrap 5; place buttons/addons directly inside '.input-group'.",
    "badge-pill": "Use 'rounded-pill' in Bootstrap 5.",
    "jumbotron": "Removed in Bootstrap 5; compose with utilities ('p-5 mb-4 bg-body-tertiary rounded-3').",
    "media": "Removed in Bootstrap 5; use flex utilities ('d-flex').",
    "card-deck": "Removed in Bootstrap 5; use '.row .row-cols-* .g-4' with '.h-100' cards.",
    "card-columns": "Removed in Bootstrap 5; use CSS grid or Masonry.",
    "thead-dark": "Use 'table-dark' on <thead> in Bootstrap 5.",
    "thead-light": "Use 'table-light' on <thead> in Bootstrap 5.",
    "font-italic": "Use 'fst-italic' in Bootstrap 5.",
    "embed-responsive": "Replaced by '.ratio' (e.g. '.ratio .ratio-16x9') in Bootstrap 5.",
}

BS4_REGEX_MIGRATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^m([lr])-(?:(sm|md|lg|xl)-)?(\d+|auto)$"), "Replace 'ml-*'/'mr-*' with RTL-aware 'ms-*'/'me-*' in Bootstrap 5."),
    (re.compile(r"^p([lr])-(?:(sm|md|lg|xl)-)?(\d+)$"), "Replace 'pl-*'/'pr-*' with RTL-aware 'ps-*'/'pe-*' in Bootstrap 5."),
    (re.compile(r"^badge-(primary|secondary|success|danger|warning|info|light|dark)$"), "Replace 'badge-*' with 'text-bg-*' (or 'bg-*') in Bootstrap 5."),
    (re.compile(r"^font-weight-(bold|bolder|semibold|normal|light|lighter)$"), "Replace 'font-weight-*' with 'fw-*' in Bootstrap 5."),
)

LEGACY_BS4_DATA_ATTRS = frozenset(
    {
        "data-toggle",
        "data-target",
        "data-dismiss",
        "data-ride",
        "data-slide",
        "data-slide-to",
        "data-parent",
        "data-placement",
        "data-content",
        "data-trigger",
        "data-spy",
        "data-offset",
    }
)

CONTAINER_CLASSES = frozenset(
    {"container", "container-fluid", "container-sm", "container-md", "container-lg", "container-xl", "container-xxl"}
)
COL_RE = re.compile(r"^col(?:-(sm|md|lg|xl|xxl))?(?:-(\d{1,2}|auto))?$")
VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})


class _BootstrapDOMAuditor(HTMLParser):
    """Lightweight HTML/JSX structure parser checking Bootstrap grid, components & ARIA."""

    def __init__(
        self,
        rel_file: str,
        bs_major: int,
        is_full_document: bool,
        findings: list[dict[str, Any]],
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.rel_file = rel_file
        self.bs_major = bs_major
        self.is_full_document = is_full_document
        self.findings = findings
        self.stack: list[dict[str, Any]] = []

    def _classes(self, attrs_dict: dict[str, str]) -> list[str]:
        raw = attrs_dict.get("class") or attrs_dict.get("classname") or ""
        return [c for c in raw.split() if c and "{" not in c and "}" not in c]

    def _has_ancestor_class(self, targets: frozenset[str]) -> bool:
        return any(targets.intersection(node["classes"]) for node in self.stack)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._process_open(tag.lower(), attrs, self_closing=(tag.lower() in VOID_TAGS))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._process_open(tag.lower(), attrs, self_closing=True)

    def _process_open(self, tag: str, attrs: list[tuple[str, str | None]], self_closing: bool) -> None:
        line_no, _ = self.getpos()
        attrs_dict = {k.lower(): (v or "") for k, v in attrs}
        classes = self._classes(attrs_dict)
        class_set = set(classes)
        parent = self.stack[-1] if self.stack else None

        # 1. Legacy BS4 classes (when BS5 detected or mixed)
        if self.bs_major >= 5:
            for cls in classes:
                if cls in BS4_TO_BS5_MAP:
                    self.findings.append(
                        {
                            "rule_id": "bs-v4-deprecated-class",
                            "severity": "medium",
                            "category": "bootstrap",
                            "file": self.rel_file,
                            "line": line_no,
                            "message": f"Bootstrap 4 class '{cls}' is deprecated/removed in Bootstrap 5.",
                            "remediation": BS4_TO_BS5_MAP[cls],
                        }
                    )
                else:
                    for pat, rem in BS4_REGEX_MIGRATIONS:
                        if pat.match(cls):
                            self.findings.append(
                                {
                                    "rule_id": "bs-v4-deprecated-class",
                                    "severity": "medium",
                                    "category": "bootstrap",
                                    "file": self.rel_file,
                                    "line": line_no,
                                    "message": f"Bootstrap 4 class '{cls}' was renamed in Bootstrap 5.",
                                    "remediation": rem,
                                }
                            )
                            break

            # Legacy data-* attributes in BS5
            for attr_name in attrs_dict:
                if attr_name in LEGACY_BS4_DATA_ATTRS:
                    bs5_name = attr_name.replace("data-", "data-bs-", 1)
                    self.findings.append(
                        {
                            "rule_id": "bs-v4-data-attribute",
                            "severity": "high",
                            "category": "bootstrap",
                            "file": self.rel_file,
                            "line": line_no,
                            "message": f"Bootstrap 4 attribute '{attr_name}' is ignored by Bootstrap 5 JS plugins.",
                            "remediation": f"Rename '{attr_name}' to '{bs5_name}'.",
                        }
                    )

        # 2. Grid system checks (partial-component aware for top-level roots)
        is_row = "row" in class_set
        has_row_cols = any(c.startswith("row-cols-") for c in classes)
        col_matches = [COL_RE.match(c) for c in classes]
        col_matches = [m for m in col_matches if m is not None]
        is_col = bool(col_matches)
        is_partial_root = (not self.is_full_document) and (parent is None)

        if is_row and not is_partial_root:
            if (
                "mx-0" not in class_set
                and not self._has_ancestor_class(CONTAINER_CLASSES)
                and not self._has_ancestor_class(frozenset({"row", "card-body", "modal-body", "offcanvas-body"}))
            ):
                self.findings.append(
                    {
                        "rule_id": "bs-row-outside-container",
                        "severity": "medium",
                        "category": "bootstrap",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": "'.row' used outside a '.container' / '.container-fluid' wrapper (negative margins cause horizontal overflow).",
                        "remediation": "Wrap '.row' inside '.container', '.container-fluid', or '.container-{bp}' (or add 'mx-0').",
                    }
                )

        if parent and "row" in parent["classes"] and tag not in {"script", "style", "template"}:
            if not is_col and not parent["has_row_cols"] and "w-100" not in class_set:
                self.findings.append(
                    {
                        "rule_id": "bs-row-non-column-child",
                        "severity": "high",
                        "category": "bootstrap",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"Direct child <{tag}> inside '.row' lacks a '.col' / '.col-*' class (and parent row has no '.row-cols-*').",
                        "remediation": "Place content inside '.col' or '.col-{bp}-{n}' wrappers, or add '.row-cols-*' on the '.row'.",
                    }
                )
            elif is_col and not parent["has_row_cols"]:
                for m in col_matches:
                    bp = m.group(1) or "xs"
                    span = m.group(2)
                    if span and span.isdigit():
                        parent["col_sums"][bp] += int(span)

        if is_col and not is_partial_root and (
            not parent or ("row" not in parent["classes"] and "form-row" not in parent["classes"])
        ):
            self.findings.append(
                {
                    "rule_id": "bs-orphan-column",
                    "severity": "medium",
                    "category": "bootstrap",
                    "file": self.rel_file,
                    "line": line_no,
                    "message": f"Column element <{tag}> with '{' '.join(m.group(0) for m in col_matches)}' is not a direct child of '.row'.",
                    "remediation": "Place '.col-*' elements directly inside a '.row' flex container.",
                }
            )

        # 3. Component markup & accessibility checks
        if "btn" in class_set and tag in {"div", "span"}:
            if attrs_dict.get("role") != "button" or "tabindex" not in attrs_dict:
                self.findings.append(
                    {
                        "rule_id": "bs-btn-non-semantic-element",
                        "severity": "high",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"Bootstrap '.btn' applied to non-interactive <{tag}> without role=\"button\" and tabindex.",
                        "remediation": "Use a native <button type=\"button\" class=\"btn ...\"> or <a href=\"...\" class=\"btn ...\"> element.",
                    }
                )

        if "btn-close" in class_set and "aria-label" not in attrs_dict:
            self.findings.append(
                {
                    "rule_id": "bs-btn-close-missing-label",
                    "severity": "high",
                    "category": "a11y",
                    "file": self.rel_file,
                    "line": line_no,
                    "message": "Bootstrap '.btn-close' button is missing 'aria-label=\"Close\"'.",
                    "remediation": "Add aria-label=\"Close\" so screen readers announce the close action.",
                }
            )

        if "modal" in class_set and "modal-dialog" not in class_set:
            missing = []
            if attrs_dict.get("tabindex") != "-1":
                missing.append('tabindex="-1"')
            if "aria-labelledby" not in attrs_dict and "aria-label" not in attrs_dict:
                missing.append("aria-labelledby or aria-label")
            if missing:
                self.findings.append(
                    {
                        "rule_id": "bs-modal-a11y-attrs",
                        "severity": "medium",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"Bootstrap '.modal' is missing {', '.join(missing)}.",
                        "remediation": "Add tabindex=\"-1\" and aria-labelledby pointing to the .modal-title ID.",
                    }
                )

        if "navbar-toggler" in class_set:
            missing = [a for a in ("aria-controls", "aria-expanded", "aria-label") if a not in attrs_dict]
            if missing:
                self.findings.append(
                    {
                        "rule_id": "bs-navbar-toggler-a11y",
                        "severity": "medium",
                        "category": "a11y",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": f"Bootstrap '.navbar-toggler' is missing {', '.join(missing)}.",
                        "remediation": "Include aria-controls, aria-expanded=\"false\", and aria-label=\"Toggle navigation\".",
                    }
                )

        if tag == "table" and "table" in class_set:
            has_responsive_ancestor = any(
                any(c == "table-responsive" or c.startswith("table-responsive-") for c in node["classes"])
                for node in self.stack
            )
            if not has_responsive_ancestor:
                self.findings.append(
                    {
                        "rule_id": "bs-table-missing-responsive-wrapper",
                        "severity": "medium",
                        "category": "responsive",
                        "file": self.rel_file,
                        "line": line_no,
                        "message": "Bootstrap '.table' is not wrapped in '.table-responsive' and may overflow narrow mobile screens.",
                        "remediation": "Wrap <table class=\"table\"> inside <div class=\"table-responsive\">.",
                    }
                )

        if not self_closing:
            node = {
                "tag": tag,
                "classes": class_set,
                "line": line_no,
                "has_row_cols": has_row_cols,
                "col_sums": defaultdict(int),
                "has_btn_close": False,
            }
            if "btn-close" in class_set and self.stack:
                for anc in reversed(self.stack):
                    if "alert-dismissible" in anc["classes"]:
                        anc["has_btn_close"] = True
                        break
            self.stack.append(node)
        elif "btn-close" in class_set:
            for anc in reversed(self.stack):
                if "alert-dismissible" in anc["classes"]:
                    anc["has_btn_close"] = True
                    break

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx]["tag"] == tag:
                node = self.stack.pop(idx)
                # Finalize row column sum check
                if "row" in node["classes"] and not node["has_row_cols"]:
                    for bp, total in sorted(node["col_sums"].items()):
                        if total > 12:
                            self.findings.append(
                                {
                                    "rule_id": "bs-grid-column-overflow",
                                    "severity": "medium",
                                    "category": "bootstrap",
                                    "file": self.rel_file,
                                    "line": node["line"],
                                    "message": f"Bootstrap '.row' sums to {total} columns at breakpoint '{bp}' (> 12 columns).",
                                    "remediation": "Adjust column widths to sum to <= 12 per row or split into separate rows / use '.row-cols-*'.",
                                }
                            )
                if "alert-dismissible" in node["classes"] and not node["has_btn_close"]:
                    self.findings.append(
                        {
                            "rule_id": "bs-alert-dismissible-no-close",
                            "severity": "low",
                            "category": "bootstrap",
                            "file": self.rel_file,
                            "line": node["line"],
                            "message": "'.alert-dismissible' does not contain a '.btn-close' dismiss button.",
                            "remediation": "Add <button type=\"button\" class=\"btn-close\" data-bs-dismiss=\"alert\" aria-label=\"Close\"></button>.",
                        }
                    )
                break


def _audit_bootstrap_scss(root: Path, cfg: dict[str, Any], findings: list[dict[str, Any]]) -> int:
    scss_files = iter_project_files(root, STYLE_EXTS, config=cfg)
    for sf in scss_files:
        text = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        if "bootstrap" not in text.lower():
            continue
        func_m = re.search(r"""@(?:import|use)\s+["'][^"']*bootstrap/scss/functions["']""", text)
        var_m = re.search(r"""@(?:import|use)\s+["'][^"']*bootstrap/scss/variables["']""", text)
        if var_m and not func_m:
            line_no = text.count("\n", 0, var_m.start()) + 1
            findings.append(
                {
                    "rule_id": "bs-scss-missing-functions",
                    "severity": "high",
                    "category": "bootstrap",
                    "file": rel,
                    "line": line_no,
                    "message": "Bootstrap SCSS imports 'variables' without importing 'bootstrap/scss/functions' first.",
                    "remediation": "Import 'bootstrap/scss/functions' before your variable overrides and 'bootstrap/scss/variables'.",
                }
            )
        elif func_m and var_m and func_m.start() > var_m.start():
            line_no = text.count("\n", 0, var_m.start()) + 1
            findings.append(
                {
                    "rule_id": "bs-scss-import-order",
                    "severity": "high",
                    "category": "bootstrap",
                    "file": rel,
                    "line": line_no,
                    "message": "Bootstrap SCSS 'variables' is imported before 'functions'.",
                    "remediation": "Order imports as: functions -> custom variable overrides -> variables -> maps -> mixins -> components.",
                }
            )
    return len(scss_files)


def audit_bootstrap_project(project_root: Path, stack: dict[str, Any] | None = None) -> dict[str, Any]:
    """Audit Bootstrap 3/4/5 markup, grid integrity, migration, ARIA, and SCSS ordering."""
    root = project_root.resolve()
    cfg = load_ui_config(root)
    stack_info = stack if stack is not None else detect_ui_stack(root)
    bs = stack_info["bootstrap"]
    bs_major = bs.get("major_version") or 5

    findings: list[dict[str, Any]] = []
    template_files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)

    for tf in template_files:
        text = safe_read_text(tf)
        rel = tf.relative_to(root).as_posix() if root.is_dir() else tf.name
        is_full_document = bool(re.search(r"<(?:!doctype\s+html|html\b|body\b)", text, re.IGNORECASE))
        normalized = mask_jsx_expressions(text, suffix=tf.suffix)
        parser = _BootstrapDOMAuditor(rel, bs_major, is_full_document, findings)
        try:
            parser.feed(normalized)
            parser.close()
        except Exception:
            continue

    scss_count = _audit_bootstrap_scss(root, cfg, findings)
    findings = filter_findings(findings, root, cfg)
    sev_counts = Counter(f["severity"] for f in findings)

    return {
        "project_root": str(root),
        "bootstrap_detected": bs["detected"],
        "bootstrap_major_version": bs_major if bs["detected"] else None,
        "templates_scanned": len(template_files),
        "stylesheets_scanned": scss_count,
        "total_findings": len(findings),
        "severity_counts": dict(sev_counts),
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Bootstrap 3/4/5 grid, migration, components, and SCSS.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or target file.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    result = audit_bootstrap_project(Path(args.path))
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(
            f"Bootstrap Audit (detected={result['bootstrap_detected']}, "
            f"v{result['bootstrap_major_version'] or '?'}): {result['total_findings']} finding(s)"
        )
        for f in result["findings"][:40]:
            print(f"  [{f['severity'].upper():<8}] {f['file']}:{f['line']} {f['rule_id']}: {f['message']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
