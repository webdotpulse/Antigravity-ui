#!/usr/bin/env python3
"""PreToolUse deliverable, config, and accessibility-regression guard for Antigravity UI.

Validates before ``write_file`` or ``edit_file`` touches disk:
  1. ``*.sarif`` files conform to OASIS SARIF v2.1.0 structure.
  2. ``deliverables/ui-findings.json`` is valid JSON with well-formed findings entries.
  3. ``ui.yaml`` / ``ui.yml`` thresholds, WCAG level, fail_on, and ignore_rules stay valid.
  4. HTML/template edits do not disable pinch-to-zoom via ``user-scalable=no`` or ``maximum-scale=1``
     regardless of attribute order in ``<meta ...>``.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from generate_ui_report import validate_sarif_dict  # noqa: E402
from runtime import parse_simple_yaml  # noqa: E402

_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_VIEWPORT_NAME_RE = re.compile(r"""\bname\s*=\s*['"]viewport['"]""", re.IGNORECASE)
_VIEWPORT_LOCK_VALUE_RE = re.compile(
    r"(?:user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*1(?:\.0+)?\b)",
    re.IGNORECASE,
)

UI_CONFIG_BASENAMES = frozenset({"ui.yaml", "ui.yml"})
VALID_WCAG_LEVELS = frozenset({"AA", "AAA"})


def has_viewport_zoom_lock(text: str) -> bool:
    """Return True if any ``<meta>`` tag sets viewport zoom lock regardless of attribute order."""
    for m in _META_TAG_RE.finditer(text):
        tag = m.group(0)
        if _VIEWPORT_NAME_RE.search(tag) and _VIEWPORT_LOCK_VALUE_RE.search(tag):
            return True
    return False


def _resolve_target_file(file_path: str, cwd: str | None) -> Path:
    p = Path(file_path)
    if p.is_absolute() or not cwd:
        return p
    return Path(cwd) / p


def _extract_candidate_texts(
    tool_name: str, args: dict[str, Any], file_path: str, cwd: str | None
) -> tuple[str, str | None]:
    if tool_name == "write_file":
        content = str(args.get("Content") or "")
        return content, content
    if tool_name == "edit_file":
        replacement = str(args.get("Replacement") or "")
        target = str(args.get("Target") or "")
        disk_path = _resolve_target_file(file_path, cwd)
        if disk_path.is_file() and not disk_path.is_symlink():
            try:
                existing = disk_path.read_text(encoding="utf-8")
                if target and target in existing:
                    return replacement, existing.replace(target, replacement)
            except OSError:
                return replacement, None
        return replacement, None
    return "", None


def evaluate_file_operation(tool_name: str, args: dict[str, Any], cwd: str | None = None) -> dict[str, str]:
    """Validate UI deliverables, ui.yaml config, and WCAG viewport zoom safety."""
    file_path = str(args.get("Path") or args.get("path") or "")
    if not file_path or tool_name not in {"write_file", "edit_file"}:
        return {"decision": "allow"}

    norm = file_path.replace("\\", "/").lower()
    base = norm.rsplit("/", 1)[-1]
    candidate_text, effective_text = _extract_candidate_texts(tool_name, args, file_path, cwd)
    full_text = effective_text if effective_text is not None else candidate_text

    # 1. SARIF v2.1.0 validation
    if norm.endswith(".sarif"):
        try:
            parsed = json.loads(full_text)
        except json.JSONDecodeError as exc:
            return {
                "decision": "deny",
                "reason": f"[antigravity-ui:invalid-sarif-json] '{file_path}' is not valid JSON: {exc}",
            }
        errors = validate_sarif_dict(parsed)
        if errors:
            return {
                "decision": "deny",
                "reason": f"[antigravity-ui:sarif-schema] Invalid SARIF v2.1.0 in '{file_path}': {'; '.join(errors[:3])}",
            }

    # 2. Structured findings JSON validation
    if base == "ui-findings.json" or norm.endswith("/ui-findings.json"):
        try:
            parsed = json.loads(full_text)
        except json.JSONDecodeError as exc:
            return {
                "decision": "deny",
                "reason": f"[antigravity-ui:invalid-findings-json] '{file_path}' is not valid JSON: {exc}",
            }
        if not isinstance(parsed, dict) or not isinstance(parsed.get("findings"), list):
            return {
                "decision": "deny",
                "reason": f"[antigravity-ui:findings-schema] '{file_path}' must be a JSON object with a 'findings' list.",
            }
        for idx, item in enumerate(parsed["findings"][:50]):
            if not isinstance(item, dict) or not item.get("rule_id") or not item.get("severity") or not item.get("message"):
                return {
                    "decision": "deny",
                    "reason": (
                        f"[antigravity-ui:findings-schema] Finding #{idx} in '{file_path}' "
                        "must include 'rule_id', 'severity', and 'message'."
                    ),
                }

    # 3. ui.yaml / ui.yml validation
    if base in UI_CONFIG_BASENAMES:
        cfg = parse_simple_yaml(full_text)
        thresholds = cfg.get("thresholds")
        if isinstance(thresholds, dict):
            if "min_health_score" in thresholds:
                score = thresholds["min_health_score"]
                if not isinstance(score, (int, float)) or isinstance(score, bool) or not (0 <= score <= 100):
                    return {
                        "decision": "deny",
                        "reason": (
                            f"[antigravity-ui:invalid-config] 'thresholds.min_health_score' in '{file_path}' "
                            f"must be a number between 0 and 100 (got {score!r})."
                        ),
                    }
            if "fail_on" in thresholds and isinstance(thresholds["fail_on"], dict):
                for sev, val in thresholds["fail_on"].items():
                    if not isinstance(val, int) or isinstance(val, bool) or val < 0:
                        return {
                            "decision": "deny",
                            "reason": (
                                f"[antigravity-ui:invalid-config] 'thresholds.fail_on.{sev}' in '{file_path}' "
                                f"must be a non-negative integer (got {val!r})."
                            ),
                        }
        a11y = cfg.get("accessibility")
        if isinstance(a11y, dict) and "wcag_level" in a11y:
            level = str(a11y["wcag_level"]).upper()
            if level not in VALID_WCAG_LEVELS:
                return {
                    "decision": "deny",
                    "reason": (
                        f"[antigravity-ui:invalid-config] 'accessibility.wcag_level' in '{file_path}' "
                        f"must be 'AA' or 'AAA' (got {a11y['wcag_level']!r})."
                    ),
                }
        if "ignore_rules" in cfg and cfg["ignore_rules"] is not None and not isinstance(cfg["ignore_rules"], list):
            return {
                "decision": "deny",
                "reason": f"[antigravity-ui:invalid-config] 'ignore_rules' in '{file_path}' must be a list of rule IDs.",
            }

    # 4. Prevent accidental WCAG 1.4.4 viewport zoom lock in templates/HTML (any attribute order)
    if not norm.endswith((".py", ".md", ".json", ".sarif", ".yaml", ".yml")) and has_viewport_zoom_lock(candidate_text):
        return {
            "decision": "force_ask",
            "reason": (
                f"[antigravity-ui:viewport-zoom-lock] '{file_path}' sets user-scalable=no or maximum-scale=1, "
                "which breaks WCAG 1.4.4 pinch-to-zoom accessibility. Confirm if intentional."
            ),
        }

    return {"decision": "allow"}


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        print(json.dumps({"decision": "allow"}))
        return 0
    try:
        event: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"decision": "allow"}))
        return 0

    if event.get("hookEventName") == "PostToolUse":
        print("{}")
        return 0

    tool_call = event.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "")
    args = tool_call.get("args") or {}
    print(json.dumps(evaluate_file_operation(tool_name, args, cwd=event.get("cwd"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
