#!/usr/bin/env python3
"""Managed zero-dependency runtime dispatcher and shared helpers for Antigravity UI."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

MIN_PYTHON = (3, 11)
MAX_PYTHON = (3, 14)

SCRIPTS_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPTS_DIR.parent
PLUGIN_JSON = PLUGIN_ROOT / "plugin.json"

DEFAULT_EXCLUDE_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "vendor",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".next",
        ".nuxt",
        ".svelte-kit",
        ".astro",
        "coverage",
        "deliverables",
        ".ui-drift",
        "target",
    }
)

DEFAULT_CONFIG: dict[str, Any] = {
    "target": {
        "url": "",
        "viewports": ["375x812", "768x1024", "1280x800", "1440x900"],
        "themes": ["light", "dark"],
    },
    "scope": {
        "include": [
            "**/*.html",
            "**/*.htm",
            "**/*.css",
            "**/*.scss",
            "**/*.sass",
            "**/*.less",
            "**/*.jsx",
            "**/*.tsx",
            "**/*.vue",
            "**/*.svelte",
            "**/*.astro",
            "**/*.blade.php",
            "**/*.jinja",
            "**/*.jinja2",
            "**/*.twig",
            "**/*.erb",
        ],
        "exclude": [
            "node_modules/**",
            "vendor/**",
            ".git/**",
            ".venv/**",
            "venv/**",
            "dist/**",
            "build/**",
            ".next/**",
            ".nuxt/**",
            "coverage/**",
            "deliverables/**",
            "**/*.min.css",
            "**/*.min.js",
        ],
    },
    "frameworks": {
        "tailwind": "auto",
        "bootstrap": "auto",
    },
    "accessibility": {
        "wcag_level": "AA",
        "min_touch_target_px": 24,
        "recommended_touch_target_px": 44,
    },
    "thresholds": {
        "min_health_score": 80,
        "max_important_per_file": 3,
        "max_specificity_score": 40,
        "max_arbitrary_tailwind_ratio": 0.25,
        "fail_on": {"critical": 1, "high": 5},
    },
    "ignore_rules": [],
    "reporting": {
        "output_dir": "deliverables",
        "sarif": True,
        "html": True,
        "pdf": True,
    },
    "drift": {
        "db_path": ".ui-drift/baselines.db",
    },
}

_WIN_DRIVE_OR_UNC_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")
_DISABLE_NEXT_RE = re.compile(
    r"agy-ui-disable-next-line(?:\s+([a-z0-9_,\s-]+?))?(?:\s*(?:\*/|-->|$))",
    re.IGNORECASE,
)
_DISABLE_LINE_RE = re.compile(
    r"agy-ui-disable-line(?:\s+([a-z0-9_,\s-]+?))?(?:\s*(?:\*/|-->|$))",
    re.IGNORECASE,
)
_JSX_EXTS = frozenset({".jsx", ".tsx", ".vue", ".svelte", ".astro"})


def check_python_version() -> tuple[bool, str]:
    """Verify running interpreter is within supported Python 3.11..3.14 bounds."""
    ver = sys.version_info[:2]
    ver_str = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = MIN_PYTHON <= ver <= MAX_PYTHON
    return ok, ver_str


def load_plugin_version() -> str:
    """Read canonical semantic version from plugin.json."""
    try:
        data = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
        return str(data.get("version", "0.0.0"))
    except (OSError, json.JSONDecodeError):
        return "0.0.0"


def resolve_within(root: Path, entry: str | Path) -> Path:
    """Resolve ``entry`` strictly inside ``root``, refusing traversal or symlink escapes."""
    raw = str(entry).strip() if not isinstance(entry, Path) else str(entry)
    if not raw or raw in {".", "./", ".\\"}:
        raise ValueError(f"Refusing empty or root-equivalent path entry: {entry!r}")
    if _WIN_DRIVE_OR_UNC_RE.match(raw) or Path(raw).is_absolute():
        raise ValueError(f"Refusing absolute or drive-prefixed path: {entry!r}")

    normalized = raw.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p and p != "."]
    if not parts:
        raise ValueError(f"Refusing degenerate path entry: {entry!r}")

    depth = 0
    for part in parts:
        if part == "..":
            depth -= 1
            if depth < 0:
                raise ValueError(f"Refusing parent traversal outside root: {entry!r}")
        else:
            depth += 1

    canonical_root = root.resolve()
    candidate = (canonical_root / Path(*parts)).resolve()
    if candidate == canonical_root or not candidate.is_relative_to(canonical_root):
        raise ValueError(f"Path resolves outside root containment: {entry!r}")
    return candidate


def _split_flow_items(inner: str) -> list[str]:
    """Split top-level comma-separated YAML flow entries respecting quotes and nesting."""
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    quote: str | None = None
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in {'"', "'"}:
            quote = ch
            buf.append(ch)
        elif ch in {"[", "{"}:
            depth += 1
            buf.append(ch)
        elif ch in {"]", "}"}:
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            item = "".join(buf).strip()
            if item:
                items.append(item)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _strip_inline_comment(raw: str) -> str:
    """Remove trailing YAML ``# comment`` outside single or double quotes."""
    quote: str | None = None
    for idx, ch in enumerate(raw):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in {'"', "'"}:
            quote = ch
        elif ch == "#" and (idx == 0 or raw[idx - 1].isspace()):
            return raw[:idx].rstrip()
    return raw.strip()


def _parse_scalar(raw: str) -> Any:
    cleaned = _strip_inline_comment(raw)
    if not cleaned:
        return None
    if cleaned[0] in {'"', "'"} and len(cleaned) >= 2 and cleaned[-1] == cleaned[0]:
        return cleaned[1:-1]
    if cleaned.startswith("[") and cleaned.endswith("]"):
        inner = cleaned[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in _split_flow_items(inner)]
    if cleaned.startswith("{") and cleaned.endswith("}"):
        inner = cleaned[1:-1].strip()
        if not inner:
            return {}
        mapping: dict[str, Any] = {}
        for part in _split_flow_items(inner):
            if ":" in part:
                k, _, v = part.partition(":")
                mapping[k.strip().strip("'\"")] = _parse_scalar(v.strip())
        return mapping
    val = cleaned.strip()
    lower = val.lower()
    if lower in {"true", "yes", "on"}:
        return True
    if lower in {"false", "no", "off"}:
        return False
    if lower in {"null", "none", "~", ""}:
        return None
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    if re.fullmatch(r"-?\d+\.\d+", val):
        return float(val)
    return val.strip("'\"")


def parse_simple_yaml(text: str) -> dict[str, Any]:
    """Minimal, safe indentation-aware YAML subset parser for ui.yaml (stdlib only)."""
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any] | list[Any], dict[str, Any] | None, str | None]] = [
        (-1, root, None, None)
    ]

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))

        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()

        current = stack[-1][1]

        if stripped.startswith("- "):
            item_val = _parse_scalar(stripped[2:].strip())
            if isinstance(current, dict) and not current and stack[-1][2] is not None and stack[-1][3] is not None:
                new_list: list[Any] = [item_val]
                parent_dict = stack[-1][2]
                parent_key = stack[-1][3]
                parent_dict[parent_key] = new_list
                stack[-1] = (stack[-1][0], new_list, parent_dict, parent_key)
            elif isinstance(current, list):
                current.append(item_val)
            continue

        if ":" not in stripped:
            continue

        key, _, rest = stripped.partition(":")
        key = key.strip().strip("'\"")
        rest = rest.strip()

        if not isinstance(current, dict):
            continue

        if not rest or rest.startswith("#"):
            child: dict[str, Any] = {}
            current[key] = child
            stack.append((indent, child, current, key))
        else:
            current[key] = _parse_scalar(rest)

    return root


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for k, v in base.items():
        if isinstance(v, dict):
            merged[k] = _deep_merge(v, {})
        elif isinstance(v, list):
            merged[k] = list(v)
        else:
            merged[k] = v
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        elif v is not None:
            merged[k] = v
    return merged


def load_ui_config(project_root: Path) -> dict[str, Any]:
    """Load ``ui.yaml`` or ``ui.yml`` merged over defaults."""
    root = project_root.resolve()
    search_dir = root.parent if root.is_file() else root
    for name in ("ui.yaml", "ui.yml"):
        candidate = search_dir / name
        if candidate.is_file() and not candidate.is_symlink():
            try:
                parsed = parse_simple_yaml(candidate.read_text(encoding="utf-8"))
                cfg = _deep_merge(DEFAULT_CONFIG, parsed)
                level = str(cfg.get("accessibility", {}).get("wcag_level", "AA")).upper()
                if level not in {"AA", "AAA"}:
                    level = "AA"
                cfg.setdefault("accessibility", {})["wcag_level"] = level
                cfg["_config_file"] = name
                cfg["_custom_scope_include"] = isinstance(parsed.get("scope"), dict) and "include" in parsed["scope"]
                return cfg
            except OSError:
                break
    cfg = _deep_merge(DEFAULT_CONFIG, {})
    cfg["_config_file"] = None
    cfg["_custom_scope_include"] = False
    return cfg


def match_glob_path(rel_posix: str, pattern: str) -> bool:
    """Match a POSIX relative path against a glob supporting ``**`` segments."""
    pat = pattern.replace("\\", "/").lstrip("./")
    if not pat:
        return False
    norm = rel_posix.replace("\\", "/").lstrip("./")
    candidates = {pat}
    if pat.startswith("**/"):
        candidates.add(pat[3:])
    if "/**/" in pat:
        candidates.add(pat.replace("/**/", "/"))
    if pat.endswith("/**"):
        prefix = pat[:-3]
        if norm == prefix or norm.startswith(prefix + "/"):
            return True
    for cand in candidates:
        if fnmatch.fnmatch(norm, cand):
            return True
        regex_parts: list[str] = []
        i = 0
        n = len(cand)
        while i < n:
            if cand[i : i + 3] == "**/":
                regex_parts.append("(?:.*/)?")
                i += 3
            elif cand[i : i + 2] == "**":
                regex_parts.append(".*")
                i += 2
            elif cand[i] == "*":
                regex_parts.append("[^/]*")
                i += 1
            elif cand[i] == "?":
                regex_parts.append("[^/]")
                i += 1
            else:
                regex_parts.append(re.escape(cand[i]))
                i += 1
        if re.fullmatch("".join(regex_parts), norm):
            return True
    return False


def iter_project_files(
    root: Path,
    extensions: frozenset[str],
    max_file_bytes: int = 1_500_000,
    extra_excludes: list[str] | None = None,
    extra_includes: list[str] | None = None,
    config: dict[str, Any] | None = None,
) -> list[Path]:
    """Walk ``root`` safely (skipping symlinks and excluded dirs/globs) for matching extensions."""
    root = root.resolve()
    if root.is_file():
        return [root] if _matches_extensions(root, extensions) else []

    cfg_excludes: list[str] = []
    cfg_includes: list[str] = []
    if config:
        scope = config.get("scope") if isinstance(config.get("scope"), dict) else {}
        if isinstance(scope.get("exclude"), list):
            cfg_excludes = [str(p) for p in scope["exclude"] if p]
        if config.get("_custom_scope_include") and isinstance(scope.get("include"), list):
            cfg_includes = [str(p) for p in scope["include"] if p]

    excludes = [*cfg_excludes, *(extra_excludes or [])]
    includes = [*(extra_includes or []), *cfg_includes]

    results: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in DEFAULT_EXCLUDE_DIRS or (Path(dirpath) / d).is_symlink():
                continue
            cand_dir = d if rel_dir == "." else f"{rel_dir}/{d}"
            if excludes and any(match_glob_path(cand_dir + "/", pat) or match_glob_path(cand_dir, pat) for pat in excludes):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname.endswith((".min.css", ".min.js")):
                continue
            fpath = Path(dirpath) / fname
            if fpath.is_symlink() or not _matches_extensions(fpath, extensions):
                continue
            rel = fpath.relative_to(root).as_posix()
            if excludes and any(match_glob_path(rel, pat) for pat in excludes):
                continue
            if includes and not any(match_glob_path(rel, pat) for pat in includes):
                continue
            try:
                if fpath.stat().st_size > max_file_bytes:
                    continue
            except OSError:
                continue
            results.append(fpath)
    return results


def _matches_extensions(path: Path, extensions: frozenset[str]) -> bool:
    name_lower = path.name.lower()
    if name_lower.endswith(".blade.php") and ".blade.php" in extensions:
        return True
    return path.suffix.lower() in extensions


def safe_read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def mask_jsx_expressions(text: str, suffix: str = "") -> str:
    """Prepare JSX/TSX/Vue/Svelte templates for stdlib HTMLParser without shifting line numbers.

    Replaces balanced ``{...}`` attribute expressions (such as ``onClick={() => save()}``)
    with quoted placeholders so ``>`` inside arrow functions or comparisons never prematurely
    terminates HTML start tags. Preserves simple literal ``attr={"value"}`` values intact.
    """
    if suffix and suffix.lower() not in _JSX_EXTS:
        return text

    # Normalize className= and htmlFor= while preserving exact line counts
    out_text = re.sub(r"\bclassName\s*=", "class=", text)
    out_text = re.sub(r"\bhtmlFor\s*=", "for=", out_text)
    # Unwrap simple string-literal JSX props: attr={"literal"} or attr={'literal'}
    out_text = re.sub(
        r"""=\s*\{\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')\s*\}""",
        r"=\1",
        out_text,
    )

    # Mask remaining ={ ... } JSX attribute expressions while preserving newlines
    chars = list(out_text)
    n = len(chars)
    i = 0
    in_quote: str | None = None
    while i < n:
        ch = chars[i]
        if in_quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in {'"', "'"}:
            in_quote = ch
            i += 1
            continue
        if ch == "=":
            j = i + 1
            while j < n and chars[j] in {" ", "\t"}:
                j += 1
            if j < n and chars[j] == "{":
                start = j
                depth = 0
                inner_q: str | None = None
                k = j
                while k < n:
                    c = chars[k]
                    if inner_q:
                        if c == "\\" and k + 1 < n:
                            k += 2
                            continue
                        if c == inner_q:
                            inner_q = None
                        k += 1
                        continue
                    if c in {'"', "'", "`"}:
                        inner_q = c
                    elif c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    k += 1
                if k < n and depth == 0:
                    # Replace `{...}` with `"{expr}"` preserving exact newlines
                    chars[start] = '"'
                    for m in range(start + 1, k):
                        if chars[m] != "\n":
                            chars[m] = " "
                    chars[k] = '"'
                    i = k + 1
                    continue
        i += 1
    return "".join(chars)


def extract_suppressions(text: str) -> dict[int, set[str]]:
    """Parse ``agy-ui-disable-next-line`` and ``agy-ui-disable-line`` comment directives."""
    suppressed: dict[int, set[str]] = {}
    for line_no, line in enumerate(text.splitlines(), start=1):
        if "agy-ui-disable-" not in line.lower():
            continue
        for regex, target_line in ((_DISABLE_NEXT_RE, line_no + 1), (_DISABLE_LINE_RE, line_no)):
            m = regex.search(line)
            if not m:
                continue
            raw_rules = (m.group(1) or "").strip()
            if not raw_rules:
                suppressed.setdefault(target_line, set()).add("*")
            else:
                rules = {r.strip().lower() for r in re.split(r"[\s,]+", raw_rules) if r.strip()}
                suppressed.setdefault(target_line, set()).update(rules or {"*"})
    return suppressed


def filter_findings(
    findings: list[dict[str, Any]],
    project_root: Path,
    cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Filter findings suppressed by ``ui.yaml`` ``ignore_rules`` or inline disable comments."""
    root = project_root.resolve()
    search_root = root.parent if root.is_file() else root
    config = cfg if cfg is not None else load_ui_config(search_root)

    ignored: set[str] = set()
    for bucket in (config.get("ignore_rules"), (config.get("thresholds") or {}).get("ignore_rules")):
        if isinstance(bucket, list):
            ignored.update(str(r).strip().lower() for r in bucket if str(r).strip())

    suppression_cache: dict[str, dict[int, set[str]]] = {}
    kept: list[dict[str, Any]] = []
    for f in findings:
        rule_id = str(f.get("rule_id", "")).strip().lower()
        if rule_id and (rule_id in ignored or "*" in ignored):
            continue

        rel_file = str(f.get("file", "")).replace("\\", "/")
        line_no = int(f.get("line") or 1)
        if rel_file and rel_file not in suppression_cache:
            fpath = search_root / rel_file
            if fpath.is_file() and not fpath.is_symlink():
                suppression_cache[rel_file] = extract_suppressions(safe_read_text(fpath))
            else:
                suppression_cache[rel_file] = {}

        line_rules = suppression_cache.get(rel_file, {}).get(line_no, set())
        if "*" in line_rules or (rule_id and rule_id in line_rules):
            continue
        kept.append(f)
    return kept


def _has_tool(binary: str) -> bool:
    try:
        res = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _cmd_doctor(as_json: bool) -> int:
    py_ok, py_ver = check_python_version()
    version = load_plugin_version()
    scripts = sorted(p.name for p in SCRIPTS_DIR.glob("*.py"))
    skills_dir = PLUGIN_ROOT / "skills"
    agents_dir = PLUGIN_ROOT / "agents"
    skill_count = (
        sum(1 for d in skills_dir.iterdir() if d.is_dir() and (d / "SKILL.md").is_file())
        if skills_dir.is_dir()
        else 0
    )
    agent_count = (
        sum(1 for f in agents_dir.iterdir() if f.is_file() and f.suffix == ".md")
        if agents_dir.is_dir()
        else 0
    )
    hooks_ok = (PLUGIN_ROOT / "hooks.json").is_file()
    manifest_ok = PLUGIN_JSON.is_file()
    win_launcher_ok = (SCRIPTS_DIR / "agy-ui.cmd").is_file()
    node_available = _has_tool("node")
    git_available = _has_tool("git")

    try:
        from ui_pdf_report import detect_pdf_engines

        pdf_engines = detect_pdf_engines()
    except Exception:
        pdf_engines = {"preferred": "stdlib", "chromium": None, "weasyprint": False, "stdlib": True}

    healthy = py_ok and manifest_ok and hooks_ok and skill_count > 0 and agent_count > 0
    report = {
        "status": "ok" if healthy else "error",
        "plugin": "antigravity-ui",
        "version": version,
        "python_version": py_ver,
        "python_supported": py_ok,
        "supported_python_range": "3.11-3.14",
        "zero_third_party_deps": True,
        "manifest_present": manifest_ok,
        "hooks_present": hooks_ok,
        "windows_launcher_present": win_launcher_ok,
        "skills_count": skill_count,
        "agents_count": agent_count,
        "scripts_count": len(scripts),
        "pdf_engines": pdf_engines,
        "optional_tools": {
            "node": node_available,
            "git": git_available,
        },
    }
    if as_json:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"Antigravity UI v{version} Doctor")
        print(f"  Status:          {report['status'].upper()}")
        print(f"  Python:          {py_ver} (supported: 3.11-3.14 -> {'OK' if py_ok else 'FAIL'})")
        print("  Dependencies:    stdlib-only (zero external packages required)")
        print(f"  Plugin Manifest: {'OK' if manifest_ok else 'MISSING'}")
        print(f"  Lifecycle Hooks: {'OK' if hooks_ok else 'MISSING'}")
        print(f"  Win Launcher:    {'OK' if win_launcher_ok else 'MISSING'}")
        print(f"  Bundled Skills:  {skill_count}")
        print(f"  Sub-Agents:      {agent_count}")
        print(f"  Python Scripts:  {len(scripts)}")
        print(
            f"  PDF Engine:      {pdf_engines['preferred']} "
            f"(chromium={'yes' if pdf_engines['chromium'] else 'no'}, "
            f"weasyprint={'yes' if pdf_engines['weasyprint'] else 'no'}, stdlib=yes)"
        )
        print(f"  Optional Tools:  node={'yes' if node_available else 'no'}, git={'yes' if git_available else 'no'}")
    return 0 if healthy else 1


def _cmd_run(script_name: str, script_args: list[str]) -> int:
    py_ok, py_ver = check_python_version()
    if not py_ok:
        sys.stderr.write(
            f"x Unsupported Python {py_ver}. Antigravity UI requires Python 3.11-3.14.\n"
        )
        return 1

    clean_name = Path(script_name).name
    if clean_name != script_name or not clean_name.endswith(".py"):
        sys.stderr.write(f"x Invalid script name {script_name!r}; pass a bare <script>.py filename.\n")
        return 1

    try:
        target = resolve_within(SCRIPTS_DIR, clean_name)
    except ValueError as exc:
        sys.stderr.write(f"x {exc}\n")
        return 1

    if not target.is_file():
        available = ", ".join(sorted(p.name for p in SCRIPTS_DIR.glob("*.py")))
        sys.stderr.write(f"x Unknown script {clean_name!r}. Available: {available}\n")
        return 1

    completed = subprocess.run([sys.executable, str(target), *script_args], check=False)
    return completed.returncode


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="agy-ui",
        description="Managed zero-dependency runtime launcher for Antigravity UI.",
    )
    sub = parser.add_subparsers(dest="command")

    doc_p = sub.add_parser("doctor", help="Verify runtime, manifests, skills, hooks, and subagents.")
    doc_p.add_argument("--json", action="store_true", help="Output machine-readable JSON.")

    sub.add_parser("version", help="Print plugin semantic version.")

    run_p = sub.add_parser("run", help="Execute a bundled Python UI analysis script.")
    run_p.add_argument("script", help="Bundled script filename in scripts/ (e.g. detect_ui_stack.py).")
    run_p.add_argument("script_args", nargs=argparse.REMAINDER, help="Arguments forwarded to script.")

    if not args_list:
        parser.print_help()
        return 0

    if args_list[0] == "run":
        if len(args_list) < 2 or args_list[1] in {"-h", "--help"}:
            run_p.print_help()
            return 0 if len(args_list) >= 2 else 1
        return _cmd_run(args_list[1], args_list[2:])

    ns = parser.parse_args(args_list)
    if ns.command == "doctor":
        return _cmd_doctor(ns.json)
    if ns.command == "version":
        print(load_plugin_version())
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
