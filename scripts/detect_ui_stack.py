#!/usr/bin/env python3
"""Deterministic frontend, CSS, Tailwind, Bootstrap, and design-token stack detector."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from runtime import DEFAULT_EXCLUDE_DIRS, iter_project_files, load_ui_config, safe_read_text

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
        ".cshtml",
    }
)
STYLE_EXTS = frozenset({".css", ".scss", ".sass", ".less"})
CONFIG_CANDIDATES = (
    "package.json",
    "tailwind.config.js",
    "tailwind.config.cjs",
    "tailwind.config.mjs",
    "tailwind.config.ts",
    "postcss.config.js",
    "postcss.config.cjs",
    "postcss.config.mjs",
    "postcss.config.ts",
    "components.json",
    "vite.config.js",
    "vite.config.ts",
    "next.config.js",
    "next.config.mjs",
    "next.config.ts",
    "nuxt.config.ts",
    "astro.config.mjs",
    "svelte.config.js",
    "angular.json",
)


def _extract_major_version(spec: str | None) -> int | None:
    if not spec:
        return None
    m = re.search(r"(\d+)", str(spec))
    return int(m.group(1)) if m else None


def _parse_json_file(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _discover_package_manifests(project_root: Path, max_depth: int = 2) -> list[Path]:
    """Find root and monorepo sub-package ``package.json`` files up to ``max_depth``."""
    found: list[Path] = []
    if project_root.is_file():
        return found
    for dirpath, dirnames, filenames in os.walk(project_root, followlinks=False):
        rel = Path(dirpath).relative_to(project_root)
        depth = 0 if rel == Path(".") else len(rel.parts)
        if depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(
                d for d in dirnames if d not in DEFAULT_EXCLUDE_DIRS and not (Path(dirpath) / d).is_symlink()
            )
        if "package.json" in filenames:
            cand = Path(dirpath) / "package.json"
            if not cand.is_symlink():
                found.append(cand)
    return found


def _apply_framework_override(
    override: Any,
    detected: bool,
    major: int | None,
    evidence: list[str],
    label: str,
) -> tuple[bool, int | None]:
    """Honor explicit ``ui.yaml`` ``frameworks.<name>`` setting (auto / false / v3 / v4 / v5)."""
    if override is None:
        return detected, major
    if override is False:
        return False, None
    raw = str(override).strip().lower()
    if raw in {"", "auto"}:
        return detected, major
    if raw in {"false", "none", "off", "disabled", "no"}:
        return False, None
    if raw in {"true", "on", "yes"}:
        if not detected:
            evidence.append(f"ui.yaml: frameworks.{label}=true")
        return True, major
    m = re.fullmatch(r"v?(\d+)", raw)
    if m:
        forced_major = int(m.group(1))
        evidence.append(f"ui.yaml: frameworks.{label}=v{forced_major}")
        return True, forced_major
    return detected, major


def detect_ui_stack(project_root: Path) -> dict[str, Any]:
    """Inspect ``project_root`` and fingerprint UI frameworks, CSS tooling, and specialists."""
    root = project_root.resolve()
    cfg = load_ui_config(root)

    pkg_paths = _discover_package_manifests(root, max_depth=2)
    deps: dict[str, str] = {}
    scripts_map: dict[str, str] = {}
    package_manifests: list[str] = []

    for pkg_path in pkg_paths:
        pkg = _parse_json_file(pkg_path)
        if not pkg:
            continue
        rel_pkg = pkg_path.relative_to(root).as_posix()
        package_manifests.append(rel_pkg)
        for section in ("dependencies", "devDependencies", "peerDependencies"):
            sec = pkg.get(section)
            if isinstance(sec, dict):
                for k, v in sec.items():
                    deps.setdefault(str(k), str(v))
        if isinstance(pkg.get("scripts"), dict):
            for sk, sv in pkg["scripts"].items():
                scripts_map.setdefault(str(sk), str(sv))

    template_files = iter_project_files(root, TEMPLATE_EXTS, config=cfg)
    style_files = iter_project_files(root, STYLE_EXTS, config=cfg)

    config_files: list[str] = []
    if root.is_dir():
        for name in CONFIG_CANDIDATES:
            if (root / name).is_file() and not (root / name).is_symlink():
                config_files.append(name)
        for pkg_path in pkg_paths:
            pkg_dir = pkg_path.parent
            if pkg_dir == root:
                continue
            for name in CONFIG_CANDIDATES:
                if name == "package.json":
                    continue
                cand = pkg_dir / name
                if cand.is_file() and not cand.is_symlink():
                    config_files.append(cand.relative_to(root).as_posix())

    frontend_frameworks: list[str] = []
    if "next" in deps:
        frontend_frameworks.append("Next.js")
    if "react" in deps:
        frontend_frameworks.append("React")
    if "nuxt" in deps:
        frontend_frameworks.append("Nuxt")
    if "vue" in deps or any(p.suffix == ".vue" for p in template_files):
        frontend_frameworks.append("Vue")
    if "@angular/core" in deps or (root / "angular.json").is_file():
        frontend_frameworks.append("Angular")
    if "svelte" in deps or any(p.suffix == ".svelte" for p in template_files):
        frontend_frameworks.append("Svelte")
    if "astro" in deps or any(p.suffix == ".astro" for p in template_files):
        frontend_frameworks.append("Astro")
    if any(p.name.endswith(".blade.php") for p in template_files):
        frontend_frameworks.append("Laravel Blade")
    if any(p.suffix in {".jinja", ".jinja2", ".twig"} for p in template_files):
        frontend_frameworks.append("Jinja/Twig")
    if any(p.suffix == ".erb" for p in template_files):
        frontend_frameworks.append("Rails ERB")
    if not frontend_frameworks and any(p.suffix in {".html", ".htm"} for p in template_files):
        frontend_frameworks.append("HTML")

    # Styling engines & component libraries
    styling_engines: list[str] = []
    if any(p.suffix in {".scss", ".sass"} for p in style_files) or "sass" in deps:
        styling_engines.append("Sass/SCSS")
    if any(p.suffix == ".less" for p in style_files) or "less" in deps:
        styling_engines.append("Less")
    if any(".module." in p.name for p in style_files):
        styling_engines.append("CSS Modules")
    if "styled-components" in deps:
        styling_engines.append("styled-components")
    if "@emotion/react" in deps or "@emotion/styled" in deps:
        styling_engines.append("Emotion")
    if "@vanilla-extract/css" in deps:
        styling_engines.append("Vanilla Extract")
    if "postcss" in deps or any(Path(c).name.startswith("postcss.config") for c in config_files):
        styling_engines.append("PostCSS")
    if any(p.suffix == ".css" for p in style_files) and "Plain CSS" not in styling_engines:
        styling_engines.append("CSS")

    ui_libraries: list[str] = []
    if any(Path(c).name == "components.json" for c in config_files):
        ui_libraries.append("shadcn/ui")
    if any(k.startswith("@radix-ui/") for k in deps):
        ui_libraries.append("Radix UI")
    if any(k.startswith("@headlessui/") for k in deps):
        ui_libraries.append("Headless UI")
    for pkg_name, label in (
        ("daisyui", "DaisyUI"),
        ("@mui/material", "Material UI"),
        ("@chakra-ui/react", "Chakra UI"),
        ("@mantine/core", "Mantine"),
        ("antd", "Ant Design"),
        ("primevue", "PrimeVue"),
        ("react-bootstrap", "React-Bootstrap"),
        ("bootstrap-vue", "BootstrapVue"),
        ("bootstrap-vue-next", "BootstrapVueNext"),
        ("flowbite", "Flowbite"),
        ("preline", "Preline UI"),
        ("lucide-react", "Lucide"),
        ("bootstrap-icons", "Bootstrap Icons"),
        ("@fortawesome/fontawesome-free", "Font Awesome"),
    ):
        if pkg_name in deps:
            ui_libraries.append(label)

    # Tailwind CSS detection (v3 vs v4, config, CDN, CSS directives, prefix)
    tw_detected = False
    tw_version_spec = deps.get("tailwindcss")
    tw_major = _extract_major_version(tw_version_spec)
    tw_evidence: list[str] = []
    tw_has_prefix = False
    tw_prefix_value: str | None = None
    tw_preflight_disabled = False
    tw_v4_css_import = False
    tw_v3_directives = False
    tw_config_files = [c for c in config_files if Path(c).name.startswith("tailwind.config")]

    if tw_version_spec:
        tw_detected = True
        tw_evidence.append(f"package.json: tailwindcss@{tw_version_spec}")
    if "@tailwindcss/vite" in deps or "@tailwindcss/postcss" in deps or "@tailwindcss/cli" in deps:
        tw_detected = True
        tw_major = tw_major or 4
        tw_evidence.append("package.json: @tailwindcss/* v4 plugin")
    for cf in tw_config_files:
        tw_detected = True
        tw_evidence.append(f"config: {cf}")
        cf_text = safe_read_text(root / cf)
        pm = re.search(r"""prefix\s*:\s*["']([^"']+)["']""", cf_text)
        if pm:
            tw_has_prefix = True
            tw_prefix_value = pm.group(1)
        if re.search(r"preflight\s*:\s*false", cf_text):
            tw_preflight_disabled = True

    # Bootstrap detection (v3/v4/v5, CDN, SCSS, data-bs-*)
    bs_detected = False
    bs_version_spec = deps.get("bootstrap") or deps.get("react-bootstrap")
    bs_major = _extract_major_version(deps.get("bootstrap"))
    bs_evidence: list[str] = []
    bs_data_bs_attrs = False
    bs_legacy_data_attrs = False
    bs_scss_imports = False

    if "bootstrap" in deps:
        bs_detected = True
        bs_evidence.append(f"package.json: bootstrap@{deps['bootstrap']}")
    if "react-bootstrap" in deps:
        bs_detected = True
        bs_evidence.append(f"package.json: react-bootstrap@{deps['react-bootstrap']}")
    if "bootstrap-vue" in deps or "bootstrap-vue-next" in deps:
        bs_detected = True
        bs_evidence.append("package.json: bootstrap-vue")

    # Scan CSS files for Tailwind directives, Bootstrap imports, custom property tokens, dark mode
    token_files: list[str] = []
    css_var_count = 0
    dark_mode_signals: list[str] = []

    for sf in style_files:
        text = safe_read_text(sf)
        rel = sf.relative_to(root).as_posix() if root.is_dir() else sf.name
        if (
            re.search(r"""@import\s+["']tailwindcss["']""", text)
            or re.search(r"@theme\s*\{", text)
            or re.search(r"@(?:custom-variant|utility|source)\s+", text)
        ):
            tw_detected = True
            tw_v4_css_import = True
            tw_major = tw_major or 4
            tw_evidence.append(f"css-v4: {rel}")
            v4_pm = re.search(r"""@import\s+["']tailwindcss["'][^;\n]*prefix\(([^)]+)\)""", text)
            if v4_pm:
                tw_has_prefix = True
                tw_prefix_value = v4_pm.group(1).strip().strip("'\"")
        if re.search(r"@tailwind\s+(?:base|components|utilities)\b", text):
            tw_detected = True
            tw_v3_directives = True
            tw_evidence.append(f"css-v3-directive: {rel}")
        if re.search(r"""@(?:import|use)\s+["'][^"']*bootstrap""", text):
            bs_detected = True
            bs_scss_imports = True
            bs_evidence.append(f"scss-import: {rel}")
        if re.search(r"--bs-[a-z0-9-]+\s*:", text):
            bs_detected = True
            bs_major = bs_major or 5
            bs_evidence.append(f"bs5-css-vars: {rel}")

        vars_found = re.findall(r"(?<![A-Za-z0-9_-])--[a-zA-Z][a-zA-Z0-9_-]*\s*:", text)
        if vars_found:
            css_var_count += len(vars_found)
            if len(vars_found) >= 5 or "token" in sf.name.lower() or "theme" in sf.name.lower():
                token_files.append(rel)

        if re.search(r"prefers-color-scheme\s*:\s*dark", text):
            dark_mode_signals.append(f"prefers-color-scheme ({rel})")
        if re.search(r"""\[data-(?:bs-)?theme\s*=\s*["']dark["']\]|\.dark\b|@custom-variant\s+dark\b""", text):
            dark_mode_signals.append(f"theme-selector ({rel})")

    # Scan templates for CDN links, Bootstrap classes/attributes, and Tailwind utility presence
    tw_template_hits = 0
    bs_template_hits = 0
    for tf in template_files:
        text = safe_read_text(tf)
        rel = tf.relative_to(root).as_posix() if root.is_dir() else tf.name
        if re.search(r"cdn\.tailwindcss\.com|tailwindcss@", text, re.IGNORECASE):
            tw_detected = True
            tw_evidence.append(f"cdn: {rel}")
        bs_cdn = re.search(r"bootstrap(?:@|/)(\d+)\.", text, re.IGNORECASE)
        if bs_cdn or re.search(r"bootstrap(?:\.min)?\.css", text, re.IGNORECASE):
            bs_detected = True
            if bs_cdn and not bs_major:
                bs_major = int(bs_cdn.group(1))
            bs_evidence.append(f"cdn: {rel}")
        if re.search(r"\bdata-bs-(?:toggle|target|dismiss|theme|ride)\s*=", text):
            bs_detected = True
            bs_data_bs_attrs = True
            bs_major = bs_major or 5
            if f"data-bs-*: {rel}" not in bs_evidence:
                bs_evidence.append(f"data-bs-*: {rel}")
            if re.search(r"""\bdata-bs-theme\s*=\s*["']dark["']""", text):
                dark_mode_signals.append(f"bs5-dark-theme ({rel})")
        if re.search(
            r"""\bdata-(?:toggle|dismiss)\s*=\s*["'](?:modal|collapse|dropdown|tab|pill|alert|tooltip|popover)["']""",
            text,
        ):
            bs_detected = True
            bs_legacy_data_attrs = True
            if not bs_major:
                bs_major = 4
        if re.search(
            r"""\b(?:btn-primary|navbar-expand-(?:sm|md|lg|xl|xxl)|form-control|container-fluid|col-(?:sm|md|lg|xl|xxl)-\d+)\b""",
            text,
        ):
            bs_template_hits += 1
        if re.search(
            r"""\b(?:flex-col|items-center|justify-between|space-y-\d+|hover:bg-|dark:bg-|sm:grid-cols-|md:flex)\b""",
            text,
        ):
            tw_template_hits += 1
        if re.search(r"""\bdark:[a-z]""", text):
            dark_mode_signals.append(f"tailwind-dark ({rel})")

    if tw_template_hits >= 1 and not tw_detected:
        tw_detected = True
        tw_evidence.append(f"utility-patterns ({tw_template_hits} file(s))")
    if bs_template_hits >= 1 and not bs_detected:
        bs_detected = True
        bs_evidence.append(f"bootstrap-classes ({bs_template_hits} file(s))")

    # Apply explicit ui.yaml framework overrides
    fw_cfg = cfg.get("frameworks") if isinstance(cfg.get("frameworks"), dict) else {}
    tw_detected, tw_major = _apply_framework_override(
        fw_cfg.get("tailwind"), tw_detected, tw_major, tw_evidence, "tailwind"
    )
    bs_detected, bs_major = _apply_framework_override(
        fw_cfg.get("bootstrap"), bs_detected, bs_major, bs_evidence, "bootstrap"
    )

    # Infer Tailwind version if still None
    if tw_detected and tw_major is None:
        tw_major = 4 if tw_v4_css_import else 3

    coexistence_risk = bool(tw_detected and bs_detected and not tw_has_prefix and not tw_preflight_disabled)

    # Recommend specialist sub-agents dynamically
    recommended_specialists: list[str] = ["ui-style", "ui-a11y", "ui-responsive", "ui-tokens", "ui-components"]
    if tw_detected:
        recommended_specialists.insert(1, "ui-tailwind")
    if bs_detected:
        recommended_specialists.insert(1, "ui-bootstrap")

    dev_command = None
    for candidate in ("dev", "start", "serve", "preview"):
        if candidate in scripts_map:
            dev_command = f"npm run {candidate}"
            break

    return {
        "project_root": str(root),
        "config_file": cfg.get("_config_file"),
        "package_manifests": package_manifests,
        "counts": {
            "template_files": len(template_files),
            "style_files": len(style_files),
            "css_custom_properties": css_var_count,
        },
        "frontend_frameworks": sorted(set(frontend_frameworks)),
        "styling_engines": sorted(set(styling_engines)),
        "ui_libraries": sorted(set(ui_libraries)),
        "config_files": config_files,
        "tailwind": {
            "detected": tw_detected,
            "major_version": tw_major if tw_detected else None,
            "version_spec": tw_version_spec,
            "has_prefix": tw_has_prefix,
            "prefix_value": tw_prefix_value,
            "preflight_disabled": tw_preflight_disabled,
            "v4_css_import": tw_v4_css_import,
            "v3_directives": tw_v3_directives,
            "config_files": tw_config_files,
            "evidence": tw_evidence[:15],
        },
        "bootstrap": {
            "detected": bs_detected,
            "major_version": bs_major if bs_detected else None,
            "version_spec": bs_version_spec,
            "has_data_bs_attrs": bs_data_bs_attrs,
            "has_legacy_data_attrs": bs_legacy_data_attrs,
            "scss_imports": bs_scss_imports,
            "evidence": bs_evidence[:15],
        },
        "framework_coexistence": {
            "tailwind_and_bootstrap": bool(tw_detected and bs_detected),
            "collision_risk": coexistence_risk,
        },
        "design_tokens": {
            "token_files": sorted(set(token_files))[:15],
            "css_custom_property_count": css_var_count,
            "dark_mode_detected": bool(dark_mode_signals),
            "dark_mode_signals": sorted(set(dark_mode_signals))[:10],
        },
        "dev_server_hint": dev_command,
        "recommended_specialists": recommended_specialists,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Detect frontend, CSS, Tailwind, Bootstrap, and token stack.")
    parser.add_argument("path", nargs="?", default=".", help="Project root or target directory.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    args = parser.parse_args(argv)

    result = detect_ui_stack(Path(args.path))
    if args.json:
        json.dump(result, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"Antigravity UI Stack Detection: {result['project_root']}")
        print(f"  Frontend:    {', '.join(result['frontend_frameworks']) or 'None detected'}")
        print(f"  Styling:     {', '.join(result['styling_engines']) or 'None detected'}")
        print(f"  Libraries:   {', '.join(result['ui_libraries']) or 'None detected'}")
        tw = result["tailwind"]
        bs = result["bootstrap"]
        print(f"  Tailwind:    {'Yes (v' + str(tw['major_version']) + ')' if tw['detected'] else 'No'}")
        print(f"  Bootstrap:   {'Yes (v' + str(bs['major_version']) + ')' if bs['detected'] else 'No'}")
        if result["framework_coexistence"]["collision_risk"]:
            print("  WARNING:     Tailwind + Bootstrap detected together without prefix/preflight isolation!")
        print(f"  Dark Mode:   {'Yes' if result['design_tokens']['dark_mode_detected'] else 'Not detected'}")
        print(f"  Specialists: {', '.join(result['recommended_specialists'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
