#!/usr/bin/env python3
"""SQLite UI quality posture baseline and regression drift engine."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from generate_ui_report import compute_ui_health_score, run_full_static_scan
from runtime import load_ui_config

SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


def _init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            label TEXT NOT NULL,
            created_at TEXT NOT NULL,
            overall_score REAL NOT NULL,
            grade TEXT NOT NULL,
            total_findings INTEGER NOT NULL,
            findings_json TEXT NOT NULL,
            stack_json TEXT
        )
        """
    )
    # Migrate older SQLite databases missing stack_json
    cols = {row[1] for row in conn.execute("PRAGMA table_info(snapshots)").fetchall()}
    if "stack_json" not in cols:
        conn.execute("ALTER TABLE snapshots ADD COLUMN stack_json TEXT")
    conn.commit()
    return conn


def fingerprint_finding(finding: dict[str, Any]) -> str:
    """Stable finding fingerprint across line shifts in the same file."""
    key_material = "|".join(
        [
            str(finding.get("rule_id", "")),
            str(finding.get("category", "")),
            str(finding.get("file", "")).replace("\\", "/"),
            str(finding.get("message", ""))[:120],
        ]
    )
    return hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:16]


def _group_by_fingerprint(findings: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group findings into severity-sorted buckets per fingerprint so duplicate occurrences are preserved."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in findings:
        grouped[fingerprint_finding(f)].append(f)
    for items in grouped.values():
        items.sort(
            key=lambda x: (
                -SEVERITY_ORDER.get(str(x.get("severity", "low")).lower(), 1),
                int(x.get("line", 0)),
            )
        )
    return grouped


def _load_findings_source(
    input_path: str | None,
    scan_dir: str | None,
    fallback_stack: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any] | None]:
    if input_path:
        raw = json.loads(Path(input_path).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and "runs" in raw:
            # SARIF input support
            findings: list[dict[str, Any]] = []
            for run in raw.get("runs", []):
                for res in run.get("results", []):
                    locs = res.get("locations") or [{}]
                    phys = (locs[0] or {}).get("physicalLocation") or {}
                    uri = (phys.get("artifactLocation") or {}).get("uri", "unknown")
                    line = (phys.get("region") or {}).get("startLine", 1)
                    props = res.get("properties") or {}
                    findings.append(
                        {
                            "rule_id": res.get("ruleId", "ui-finding"),
                            "severity": props.get("severity", "medium"),
                            "category": props.get("category", "style"),
                            "file": uri,
                            "line": line,
                            "message": (res.get("message") or {}).get("text", ""),
                        }
                    )
            return findings, compute_ui_health_score(findings, stack=fallback_stack), fallback_stack
        findings = raw.get("findings", []) if isinstance(raw, dict) else raw
        stack = raw.get("stack") if isinstance(raw, dict) and isinstance(raw.get("stack"), dict) else fallback_stack
        health = (
            raw.get("health")
            if isinstance(raw, dict) and isinstance(raw.get("health"), dict)
            else compute_ui_health_score(findings, stack=stack)
        )
        return findings, health, stack

    report = run_full_static_scan(Path(scan_dir or "."))
    return report["findings"], report["health"], report.get("stack")


def save_baseline(
    db_path: Path,
    label: str,
    findings: list[dict[str, Any]],
    health: dict[str, Any],
    stack: dict[str, Any] | None = None,
) -> dict[str, Any]:
    conn = _init_db(db_path)
    try:
        now = datetime.now(UTC).isoformat()
        cur = conn.execute(
            """
            INSERT INTO snapshots (label, created_at, overall_score, grade, total_findings, findings_json, stack_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                label,
                now,
                float(health["overall_score"]),
                str(health["grade"]),
                len(findings),
                json.dumps(findings),
                json.dumps(stack) if stack is not None else None,
            ),
        )
        conn.commit()
        return {
            "snapshot_id": cur.lastrowid,
            "label": label,
            "created_at": now,
            "overall_score": health["overall_score"],
            "grade": health["grade"],
            "total_findings": len(findings),
        }
    finally:
        conn.close()


def _fetch_baseline_row(conn: sqlite3.Connection, baseline_label: str | None) -> tuple[Any, ...] | None:
    if baseline_label:
        return conn.execute(
            "SELECT id, label, created_at, overall_score, grade, findings_json, stack_json "
            "FROM snapshots WHERE label = ? ORDER BY id DESC LIMIT 1",
            (baseline_label,),
        ).fetchone()
    return conn.execute(
        "SELECT id, label, created_at, overall_score, grade, findings_json, stack_json "
        "FROM snapshots ORDER BY id DESC LIMIT 1"
    ).fetchone()


def compare_against_baseline(
    db_path: Path,
    current_findings: list[dict[str, Any]],
    current_health: dict[str, Any],
    baseline_label: str | None = None,
) -> dict[str, Any]:
    conn = _init_db(db_path)
    try:
        row = _fetch_baseline_row(conn, baseline_label)
        if not row:
            return {"error": "No UI drift baseline snapshot found. Run 'ui_drift.py baseline' first."}

        base_id, base_label, base_ts, base_score, base_grade, base_json, _stack_json = row
        base_findings: list[dict[str, Any]] = json.loads(base_json)

        # Multiset diff per fingerprint so duplicate occurrences in the same file are never hidden
        base_buckets = _group_by_fingerprint(base_findings)
        curr_buckets = _group_by_fingerprint(current_findings)

        new_items: list[dict[str, Any]] = []
        regressed_items: list[dict[str, Any]] = []
        fixed_items: list[dict[str, Any]] = []
        unchanged_count = 0

        all_fps = set(base_buckets) | set(curr_buckets)
        for fp in sorted(all_fps):
            b_list = base_buckets.get(fp, [])
            c_list = curr_buckets.get(fp, [])
            paired = min(len(b_list), len(c_list))
            for idx in range(paired):
                old_sev = SEVERITY_ORDER.get(str(b_list[idx].get("severity", "low")).lower(), 1)
                new_sev = SEVERITY_ORDER.get(str(c_list[idx].get("severity", "low")).lower(), 1)
                if new_sev > old_sev:
                    regressed_items.append(c_list[idx])
                else:
                    unchanged_count += 1
            if len(c_list) > paired:
                new_items.extend(c_list[paired:])
            if len(b_list) > paired:
                fixed_items.extend(b_list[paired:])

        score_delta = round(float(current_health["overall_score"]) - float(base_score), 1)
        has_regression = bool(new_items or regressed_items or score_delta < 0)

        return {
            "baseline": {
                "snapshot_id": base_id,
                "label": base_label,
                "created_at": base_ts,
                "overall_score": base_score,
                "grade": base_grade,
                "total_findings": len(base_findings),
            },
            "current": {
                "overall_score": current_health["overall_score"],
                "grade": current_health["grade"],
                "total_findings": len(current_findings),
            },
            "score_delta": score_delta,
            "has_regression": has_regression,
            "counts": {
                "new": len(new_items),
                "regressed": len(regressed_items),
                "fixed": len(fixed_items),
                "unchanged": unchanged_count,
            },
            "new_findings": new_items,
            "regressed_findings": regressed_items,
            "fixed_findings": fixed_items,
        }
    finally:
        conn.close()


def list_history(db_path: Path, limit: int = 20) -> list[dict[str, Any]]:
    conn = _init_db(db_path)
    try:
        rows = conn.execute(
            "SELECT id, label, created_at, overall_score, grade, total_findings FROM snapshots ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "snapshot_id": r[0],
                "label": r[1],
                "created_at": r[2],
                "overall_score": r[3],
                "grade": r[4],
                "total_findings": r[5],
            }
            for r in rows
        ]
    finally:
        conn.close()


def _resolve_db_path(cli_db: str | None, scan_dir: str | None) -> Path:
    if cli_db:
        return Path(cli_db)
    cfg = load_ui_config(Path(scan_dir or "."))
    configured = (cfg.get("drift") or {}).get("db_path")
    return Path(str(configured or ".ui-drift/baselines.db"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SQLite UI quality baseline & regression monitor.")
    sub = parser.add_subparsers(dest="command", required=True)

    base_p = sub.add_parser("baseline", help="Record a new UI posture baseline snapshot.")
    base_p.add_argument("--db", default=None, help="Path to SQLite drift database (defaults to ui.yaml drift.db_path).")
    base_p.add_argument("--label", default="main", help="Label for this snapshot (e.g. main, v1.2.0).")
    base_p.add_argument("--input", help="Existing ui-findings.json or SARIF file.")
    base_p.add_argument("--scan", default=".", help="Directory to scan if --input is omitted.")
    base_p.add_argument("--json", action="store_true", help="Output JSON.")

    cmp_p = sub.add_parser("compare", help="Compare current UI scan against a stored baseline.")
    cmp_p.add_argument("--db", default=None, help="Path to SQLite drift database (defaults to ui.yaml drift.db_path).")
    cmp_p.add_argument("--baseline", help="Optional baseline label to compare against (defaults to latest).")
    cmp_p.add_argument("--input", help="Existing ui-findings.json or SARIF file.")
    cmp_p.add_argument("--scan", default=".", help="Directory to scan if --input is omitted.")
    cmp_p.add_argument("--drift-out", help="Optional path to write drift comparison JSON for HTML reporting.")
    cmp_p.add_argument("--fail-on-regression", action="store_true", help="Exit 1 if new or regressed findings appear.")
    cmp_p.add_argument("--json", action="store_true", help="Output JSON.")

    hist_p = sub.add_parser("history", help="Show stored UI drift baseline snapshots.")
    hist_p.add_argument("--db", default=None, help="Path to SQLite drift database (defaults to ui.yaml drift.db_path).")
    hist_p.add_argument("--limit", type=int, default=20, help="Maximum number of snapshots to show.")
    hist_p.add_argument("--json", action="store_true", help="Output JSON.")

    args = parser.parse_args(argv)
    db_path = _resolve_db_path(args.db, getattr(args, "scan", "."))

    if args.command == "baseline":
        findings, health, stack = _load_findings_source(args.input, args.scan)
        res = save_baseline(db_path, args.label, findings, health, stack=stack)
        if args.json:
            json.dump(res, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            print(f"Saved UI baseline #{res['snapshot_id']} ({res['label']}): {res['overall_score']}/100 ({res['grade']}), {res['total_findings']} finding(s)")
        return 0

    if args.command == "compare":
        # Reuse baseline stack when comparing SARIF inputs so pillar weights stay consistent
        fallback_stack: dict[str, Any] | None = None
        if args.input and db_path.is_file():
            conn = _init_db(db_path)
            try:
                row = _fetch_baseline_row(conn, args.baseline)
                if row and row[6]:
                    fallback_stack = json.loads(row[6])
            finally:
                conn.close()

        findings, health, _stack = _load_findings_source(args.input, args.scan, fallback_stack=fallback_stack)
        res = compare_against_baseline(db_path, findings, health, baseline_label=args.baseline)
        if args.drift_out and "error" not in res:
            out_p = Path(args.drift_out)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
        if args.json:
            json.dump(res, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            if "error" in res:
                print(f"x {res['error']}", file=sys.stderr)
                return 1
            c = res["counts"]
            print(
                f"UI Drift vs '{res['baseline']['label']}': score {res['baseline']['overall_score']} -> "
                f"{res['current']['overall_score']} ({res['score_delta']:+.1f}) | "
                f"new={c['new']}, regressed={c['regressed']}, fixed={c['fixed']}, unchanged={c['unchanged']}"
            )
        if "error" in res:
            return 1
        return 1 if (args.fail_on_regression and res["has_regression"]) else 0

    if args.command == "history":
        rows = list_history(db_path, limit=args.limit)
        if args.json:
            json.dump({"snapshots": rows}, sys.stdout, indent=2)
            sys.stdout.write("\n")
        else:
            for r in rows:
                print(f"  #{r['snapshot_id']} [{r['label']}] {r['created_at']} :: {r['overall_score']}/100 ({r['grade']}) - {r['total_findings']} finding(s)")
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
