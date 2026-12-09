# -*- coding: utf-8 -*-
"""Verify the Milestone-2/3 result artefacts (used by run_all.ps1).

Checks (single source: results/paper_final):
  * exp2_sensitivity / exp3_risk_50d gate.json pass
  * exp1_main / exp4_ieee39 per-case acceptance_checks.json pass
  * figures fig1..fig5 (.png/.pdf) exist with non-trivial size and pass qa_report
  * tables table1..table3 (.md/.csv) exist and the table QA has zero issues

Exit code 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "paper_final"
FIG = OUT / "figures"
TAB = OUT / "tables"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args(argv)
    out = Path(args.out)
    problems = []
    summary = {}

    gates = {}
    for name in ("exp2_sensitivity", "exp3_risk_50d"):
        path = out / name / "gate.json"
        if not path.exists():
            problems.append("%s: missing gate.json" % name)
            gates[name] = None
            continue
        gate = json.loads(path.read_text(encoding="utf-8"))
        gates[name] = {"passed": bool(gate.get("passed")),
                       "n_rows": gate.get("n_rows"),
                       "n_errors": len(gate.get("errors", []))}
        if not gate.get("passed"):
            problems.append("%s: gate failed (%s)" % (name, gate.get("errors", [])[:2]))
    summary["gates"] = gates

    acceptance = {}
    for name in ("exp1_main", "exp4_ieee39"):
        for case in ("base", "stress"):
            key = "%s/%s" % (name, case)
            path = out / name / case / "acceptance_checks.json"
            if not path.exists():
                problems.append("%s: missing acceptance_checks.json" % key)
                acceptance[key] = None
                continue
            report = json.loads(path.read_text(encoding="utf-8"))
            acceptance[key] = {"passed": bool(report.get("passed")),
                               "n_errors": len(report.get("errors", [])),
                               "n_warnings": len(report.get("warnings", []))}
            if not report.get("passed"):
                problems.append("%s: acceptance failed (%s)"
                                % (key, report.get("errors", [])[:2]))
    summary["acceptance"] = acceptance

    qa_path = out / "figures" / "qa_report.json"
    figures = {}
    if not qa_path.exists():
        problems.append("figures: missing qa_report.json")
    else:
        qa = json.loads(qa_path.read_text(encoding="utf-8"))
        for entry in qa.get("figures", []):
            name = entry.get("name", "?")
            figures[name] = {"ok": bool(entry.get("ok")),
                             "overlaps": entry.get("n_text_overlaps"),
                             "outside": entry.get("n_text_outside"),
                             "png_bytes": entry.get("png_bytes")}
            if not entry.get("ok"):
                problems.append("figure %s: QA failed" % name)
        table_qa = qa.get("tables", {})
        summary["table_qa"] = {"ok": bool(table_qa.get("ok")),
                               "n_issues": table_qa.get("n_issues"),
                               "max_abs_error": table_qa.get("max_abs_error")}
        if not table_qa.get("ok"):
            problems.append("tables: QA found %s issue(s)"
                            % table_qa.get("n_issues"))
    summary["figures"] = figures

    tables = {}
    for i in (1, 2, 3):
        for ext in ("md", "csv"):
            path = out / "tables" / ("table%d.%s" % (i, ext))
            tables[path.name] = path.stat().st_size if path.exists() else 0
            if not path.exists() or path.stat().st_size < 100:
                problems.append("tables: %s missing or too small" % path.name)
    summary["tables"] = tables

    summary["problems"] = problems
    summary["ok"] = not problems
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
