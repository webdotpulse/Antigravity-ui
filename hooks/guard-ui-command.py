#!/usr/bin/env python3
"""PreToolUse command safety guard for Antigravity UI.

Blocks destructive shell operations and unapproved global package mutations during UI audits.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any

BLOCKED_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "destructive-rm",
        re.compile(r"\brm\s+-[a-z]*(?:r[a-z]*f|f[a-z]*r)[a-z]*\s+(?:/|~|\$HOME)(?:\s|$)", re.IGNORECASE),
        "Refusing destructive recursive deletion targeting filesystem root or home directory.",
    ),
    (
        "remote-pipe-shell",
        re.compile(r"\b(?:curl|wget)\b[\s\S]*\|\s*(?:ba|z|da)?sh\b", re.IGNORECASE),
        "Refusing unverified remote script execution piped directly to a shell.",
    ),
)

ASK_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "global-npm-install",
        re.compile(r"\bnpm\s+(?:i|install)\s+(?:[^\n]*\s)?(?:-g|--global)\b", re.IGNORECASE),
        "Installing global npm packages modifies the host environment and requires user confirmation.",
    ),
    (
        "system-pip-install",
        re.compile(r"\bpip3?\s+install\b[^\n]*--break-system-packages\b", re.IGNORECASE),
        "Mutating system Python packages requires explicit user confirmation.",
    ),
)


def evaluate_command(command: str) -> dict[str, str]:
    """Evaluate a shell command and return an Antigravity PreToolUse hook decision."""
    cmd = str(command or "")
    for rule_id, pattern, message in BLOCKED_PATTERNS:
        if pattern.search(cmd):
            return {
                "decision": "deny",
                "reason": f"[antigravity-ui:{rule_id}] {message}",
            }
    for rule_id, pattern, message in ASK_PATTERNS:
        if pattern.search(cmd):
            return {
                "decision": "force_ask",
                "reason": f"[antigravity-ui:{rule_id}] {message}",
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
    args = tool_call.get("args") or {}
    cmd = str(args.get("CommandLine") or args.get("command") or "")
    print(json.dumps(evaluate_command(cmd)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
