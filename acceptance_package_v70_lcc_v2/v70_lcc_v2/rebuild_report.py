# -*- coding: utf-8 -*-
"""Rebuild ``report.md`` from an existing result directory (no re-solving).

Usage:
    python -m v70_lcc_v2.rebuild_report results/v70_lcc/base_run6
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from .report import build_report


def _read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _to_number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def rebuild(out_dir):
    out = Path(out_dir)
    cfg = json.loads((out / "config_used.json").read_text(encoding="utf-8"))
    scenario = json.loads((out / "scenario_metadata.json").read_text(encoding="utf-8"))
    validation = json.loads((out / "validation_checks.json").read_text(encoding="utf-8"))
    benchmark = None
    if (out / "benchmark" / "metrics.json").exists():
        benchmark = {"metrics": json.loads((out / "benchmark" / "metrics.json")
                                           .read_text(encoding="utf-8"))}
    arms = {}
    for arm_dir in sorted(out.iterdir()):
        if not arm_dir.is_dir() or arm_dir.name in ("benchmark", "logs"):
            continue
        metrics_path = arm_dir / "metrics.json"
        if metrics_path.exists():
            arms[arm_dir.name] = {"metrics": json.loads(metrics_path.read_text(encoding="utf-8")),
                                  "failed": False}
    line_cmp = [{k: _to_number(v) for k, v in row.items()}
                for row in _read_csv(out / "comparison_line_feedback.csv")]
    carbon_cmp = [{k: _to_number(v) for k, v in row.items()}
                  for row in _read_csv(out / "comparison_carbon_budget.csv")]
    results = {"meta": {"scenario": scenario, "python": sys.version,
                        "started": scenario.get("name", "")},
               "validation": validation, "benchmark": benchmark}
    text = build_report(cfg, out, results, arms, line_cmp, carbon_cmp)
    (out / "report.md").write_text(text, encoding="utf-8")
    return out / "report.md"


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "results/v70_lcc/base_run6"
    print(rebuild(target))
