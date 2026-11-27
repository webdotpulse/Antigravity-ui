"""Tests for detect_ui_stack.py frontend, Tailwind, Bootstrap, monorepo, and ui.yaml overrides."""

from __future__ import annotations

import json
from pathlib import Path

import detect_ui_stack


def test_detects_react_tailwind_v4_and_tokens(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {"react": "^19.0.0", "next": "^15.0.0", "tailwindcss": "^4.1.0"},
                "devDependencies": {"@tailwindcss/postcss": "^4.1.0"},
                "scripts": {"dev": "next dev"},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.css").write_text(
        '@import "tailwindcss";\n@theme { --color-brand: #0284c7; --color-ink: #0f172a; --a: 1; --b: 2; --c: 3; }\n'
        "@media (prefers-color-scheme: dark) { :root { --color-ink: #f8fafc; } }\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "Page.tsx").write_text(
        'export default function Page() { return <main className="flex flex-col dark:bg-slate-900">Hi</main>; }\n',
        encoding="utf-8",
    )

    res = detect_ui_stack.detect_ui_stack(tmp_path)
    assert "React" in res["frontend_frameworks"]
    assert "Next.js" in res["frontend_frameworks"]
    assert res["tailwind"]["detected"] is True
    assert res["tailwind"]["major_version"] == 4
    assert res["tailwind"]["v4_css_import"] is True
    assert res["bootstrap"]["detected"] is False
    assert res["design_tokens"]["dark_mode_detected"] is True
    assert "ui-tailwind" in res["recommended_specialists"]
    assert "ui-bootstrap" not in res["recommended_specialists"]
    assert res["dev_server_hint"] == "npm run dev"


def test_detects_tailwind_bootstrap_coexistence_collision(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"tailwindcss": "^3.4.0", "bootstrap": "^5.3.3"}}),
        encoding="utf-8",
    )
    (tmp_path / "tailwind.config.js").write_text("module.exports = { content: ['./src/**/*.html'] };\n", encoding="utf-8")
    (tmp_path / "index.html").write_text('<button class="btn btn-primary" data-bs-toggle="modal">Open</button>\n', encoding="utf-8")

    res = detect_ui_stack.detect_ui_stack(tmp_path)
    assert res["tailwind"]["detected"] is True
    assert res["bootstrap"]["detected"] is True
    assert res["bootstrap"]["major_version"] == 5
    assert res["framework_coexistence"]["tailwind_and_bootstrap"] is True
    assert res["framework_coexistence"]["collision_risk"] is True
    assert "ui-tailwind" in res["recommended_specialists"]
    assert "ui-bootstrap" in res["recommended_specialists"]


def test_prefixed_tailwind_clears_collision_risk(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"tailwindcss": "^3.4.0", "bootstrap": "^5.3.3"}}),
        encoding="utf-8",
    )
    (tmp_path / "tailwind.config.js").write_text(
        "module.exports = { prefix: 'tw-', corePlugins: { preflight: false }, content: ['./src/**/*.html'] };\n",
        encoding="utf-8",
    )
    res = detect_ui_stack.detect_ui_stack(tmp_path)
    assert res["tailwind"]["has_prefix"] is True
    assert res["tailwind"]["prefix_value"] == "tw-"
    assert res["tailwind"]["preflight_disabled"] is True
    assert res["framework_coexistence"]["collision_risk"] is False


def test_monorepo_subpackage_and_ui_yaml_framework_overrides(tmp_path: Path) -> None:
    web = tmp_path / "apps" / "web"
    web.mkdir(parents=True)
    (web / "package.json").write_text(
        json.dumps({"dependencies": {"vue": "^3.5.0", "tailwindcss": "^3.4.0", "bootstrap": "^5.3.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "ui.yaml").write_text(
        "frameworks:\n  tailwind: v4\n  bootstrap: false\n",
        encoding="utf-8",
    )
    res = detect_ui_stack.detect_ui_stack(tmp_path)
    assert "apps/web/package.json" in res["package_manifests"]
    assert "Vue" in res["frontend_frameworks"]
    assert res["tailwind"]["detected"] is True
    assert res["tailwind"]["major_version"] == 4
    assert res["bootstrap"]["detected"] is False
    assert "ui-bootstrap" not in res["recommended_specialists"]
