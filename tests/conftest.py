"""Shared pytest configuration adding scripts/ and hooks/ to sys.path."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for folder in ("scripts", "hooks"):
    p = str(REPO_ROOT / folder)
    if p not in sys.path:
        sys.path.insert(0, p)
