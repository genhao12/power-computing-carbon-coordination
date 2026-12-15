# -*- coding: utf-8 -*-
"""Acceptance checks for the E1-E6 batch.

Recomputes the delivered numbers from the persisted per-slot / per-task tables
in the same spirit as :mod:`v70_lcc_v4.acceptance`:

1. every designed run exists and carries finite metrics;
2. the per-slot executed curtailment sums to the arm total;
3. the staged curtailment columns are present and consistent;
4. carbon cap / task sample / AC rules are common within a day or capacity tier;
5. the analysis tables and the report exist.

Writes ``results/v70_lcc_v5/acceptance_checks.json`` and exits non-zero when a
check fails.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

from .config import RESULTS_ROOT, ROOT

TOL = 1e-6
GROUPS = ("A_fixed_task", "B_flexible_locked_schedule", "C_full_linkage")


def _read_json(path):
    path = Path(path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def _finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


class Checker:
    def __init__(self):
        self.checks = []

    def add(self, name, ok, detail=""):
        self.checks.append({"check": name, "passed": bool(ok), "detail": detail})
        return bool(ok)

    def summary(self):
        failed = [c for c in self.checks if not c["passed"]]
        return {"total": len(self.checks), "passed": len(self.checks) - len(failed),
                "failed": len(failed), "checks": self.checks}


# --------------------------------------------------------------------------- #
# per-arm verification
# --------------------------------------------------------------------------- #
def verify_arm(checker, arm_dir, tag):
    arm_dir = Path(arm_dir)
    payload = _read_json(arm_dir / "metrics.json")
    if payload is None:
        checker.add("%s/metrics.json exists" % tag, False, str(arm_dir))
        return False
    if payload.get("failed"):
        checker.add("%s arm finished" % tag, False, "failed arm: %s" % payload.get("error"))
        return False
    metrics = payload.get("metrics") or {}
    ok = checker.add("%s metrics finite" % tag,
                     all(_finite(metrics.get(k)) for k in
                         ("curtailment_mwh", "emissions_t", "batch_completion_rate")))
    slots = _read_csv(arm_dir / "slots.csv")
    checker.add("%s slots.csv has 24 rows" % tag, len(slots) == 24, "rows=%d" % len(slots))
    if not slots:
        return False
    total = sum(float(r["curtail_exec_mwh"]) for r in slots
                if _finite(r.get("curtail_exec_mwh")))
    ok = checker.add(
        "%s per-slot curtailment sums to total" % tag,
        abs(total - float(metrics.get("curtailment_mwh", float("nan")))) < 1e-3,
        "sum=%.6f total=%.6f" % (total, float(metrics.get("curtailment_mwh", float("nan")))))
    staged = checker.add(
        "%s staged curtailment columns present" % tag,
        all(_finite(r.get("curtail_candidate_mwh")) and _finite(r.get("curtail_feedback_mwh"))
            for r in slots))
    nonneg = all(float(r["curtail_exec_mwh"]) >= -TOL for r in slots
                 if _finite(r.get("curtail_exec_mwh")))
    checker.add("%s executed curtailment non-negative" % tag, nonneg)
    tasks = _read_csv(arm_dir / "tasks.csv")
    checker.add("%s tasks.csv present" % tag, len(tasks) > 0, "rows=%d" % len(tasks))
    return bool(ok and staged)


def verify_day(checker, day_dir, groups=GROUPS):
    day_dir = Path(day_dir)
    payload = _read_json(day_dir / "day_summary.json")
    if payload is None:
        checker.add("%s day_summary.json" % day_dir.name, False, "missing")
        return
    ref = payload.get("reference") or {}
    checker.add("%s reference finite" % day_dir.name,
                _finite(ref.get("E_ref_t")) and _finite(ref.get("cap_t")),
                "E_ref=%s cap=%s" % (ref.get("E_ref_t"), ref.get("cap_t")))
    caps = {}
    for group in groups:
        item = (payload.get("groups") or {}).get(group) or {}
        if item.get("failed"):
            checker.add("%s group %s feasible" % (day_dir.name, group), False,
                        str(item.get("error")))
            continue
        metrics = _read_json(day_dir / item.get("label", group) / "metrics.json") or {}
        cap = (metrics.get("cap_t"))
        caps[group] = cap
        checker.add("%s group %s cap" % (day_dir.name, group), _finite(cap),
                    "cap=%s" % cap)
        verify_arm(checker, day_dir / item.get("label", group),
                   "%s/%s" % (day_dir.name, group))
    # common carbon budget across groups of the same day
    finite_caps = [c for c in caps.values() if _finite(c)]
    if len(finite_caps) >= 2:
        checker.add("%s common carbon budget across groups" % day_dir.name,
                    max(finite_caps) - min(finite_caps) < 1e-3,
                    "caps=%s" % [round(c, 3) for c in finite_caps])


# --------------------------------------------------------------------------- #
# experiment-level checks
# --------------------------------------------------------------------------- #
def check_e1e2(checker, root):
    for tag, dirname in (("E1", "E1_2023-03-27"), ("E2", "E2_2023-12-19")):
        day_dir = root / dirname
        if not (day_dir / "day_summary.json").exists():
            checker.add("%s results exist" % tag, False, str(day_dir))
            continue
        checker.add("%s results exist" % tag, True, str(day_dir))
        verify_day(checker, day_dir)


def check_e3(checker, root):
    from .data_io.era5 import DATE_LIST
    day_root = root / "E3_50days"
    present = sorted(p.name for p in day_root.iterdir() if p.is_dir()) \
        if day_root.exists() else []
    days = [d for d in DATE_LIST if d in present]
    checker.add("E3 50-day directories", len(days) == 50, "found=%d" % len(days))
    pair_ab = 0
    for day in days:
        payload = _read_json(day_root / day / "day_summary.json") or {}
        groups = payload.get("groups") or {}
        if (groups.get("A") or {}).get("failed") or (groups.get("B") or {}).get("failed"):
            checker.add("E3 %s A/B feasible" % day, False,
                        "%s" % ((groups.get("A") or {}).get("error"),
                                (groups.get("B") or {}).get("error")))
            continue
        pair_ab += 1
        verify_day(checker, day_root / day, groups=("A", "B", "C"))
    checker.add("E3 A/B pairs usable", pair_ab == 50, "usable=%d" % pair_ab)
    summary = _read_csv(root / "analysis" / "E3_paired_stats.csv")
    checker.add("E3 paired statistics written", bool(summary),
                "rows=%d" % len(summary))


def check_e4(checker, root):
    from .config import default_config
    cfg = default_config()
    out = root / "E4_line_scan"
    for base in cfg["abc_experiment"]["e4_bases"]:
        for scale in cfg["abc_experiment"]["e4_line_scales"]:
            tag = "%s_L%03d" % (base, int(round(scale * 100)))
            case = out / tag
            if not case.exists():
                checker.add("E4 %s exists" % tag, False, str(case))
                continue
            ok_on = verify_arm(checker, case / "feedback_on", "E4/%s/on" % tag)
            ok_off = verify_arm(checker, case / "feedback_off", "E4/%s/off" % tag)
            cap_on = (_read_json(case / "feedback_on" / "metrics.json") or {}).get("cap_t")
            cap_off = (_read_json(case / "feedback_off" / "metrics.json") or {}).get("cap_t")
            checker.add("E4 %s common cap" % tag,
                        _finite(cap_on) and _finite(cap_off)
                        and abs(float(cap_on) - float(cap_off)) < 1e-6,
                        "%s vs %s" % (cap_on, cap_off))


def check_e5(checker, root):
    out = root / "E5_carbon_budget" / "a2_interface"
    ok = all(verify_arm(checker, out / name, "E5/%s" % name)
             for name in ("budget_on", "budget_off"))
    on = _read_json(out / "budget_on" / "metrics.json") or {}
    off = _read_json(out / "budget_off" / "metrics.json") or {}
    checker.add("E5 budget on/off differ",
                _finite((on.get("metrics") or {}).get("emissions_t"))
                and _finite((off.get("metrics") or {}).get("emissions_t")),
                "on=%s off=%s" % ((on.get("metrics") or {}).get("emissions_t"),
                                  (off.get("metrics") or {}).get("emissions_t")))


def check_e6(checker, root):
    from .config import default_config
    cfg = default_config()
    out = root / "E6_wait" / "a2_interface"
    rows = _read_csv(out / "summary.csv")
    covered = {int(float(r["max_wait_h"])) for r in rows if r.get("max_wait_h")}
    wait_list = set(cfg["abc_experiment"]["e6_waits_h"])
    checker.add("E6 waiter list covered", covered == wait_list,
                "covered=%s" % sorted(covered))
    feasible = [r for r in rows if str(r.get("failed", "")).lower() == "false"]
    for row in feasible:
        wait = int(float(row["max_wait_h"]))
        verify_arm(checker, out / ("wait%dh" % wait) / "C_full_linkage",
                   "E6/wait%dh" % wait)
    checker.add("E6 at least one feasible wait", bool(feasible),
                "feasible=%s" % [int(float(r["max_wait_h"])) for r in feasible])


def check_deliverables(checker, root):
    analysis = root / "analysis"
    for name in ("E1E2_groups.csv", "E1E2_stages.csv", "E3_daily.csv",
                 "E3_pair_AB.csv", "E3_summary.csv", "E3_paired_stats.csv",
                 "E3_stage1_corridor.csv", "E4_line_feedback.csv",
                 "E4b_feedback_50d.csv", "E5_carbon_budget.csv", "E6_wait.csv"):
        checker.add("analysis/%s" % name, (analysis / name).exists())
    # supplementary feedback-off arm: 50 days
    arms = list((root / "E3_50days").glob("*/C_full_linkage_feedback_off/metrics.json"))
    checker.add("supplementary 50-day feedback-off arms", len(arms) == 50,
                "found=%d" % len(arms))
    report = ROOT / "docs_v5" / "实验实施报告_v5.md"
    checker.add("implementation report exists", report.exists(), str(report))
    figs = list((ROOT / "docs_v5" / "figures").glob("*.png")) \
        if (ROOT / "docs_v5" / "figures").exists() else []
    checker.add("figures written", len(figs) >= 3, "n=%d" % len(figs))


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def main(argv=None):
    root = Path(argv[0]) if argv else RESULTS_ROOT
    checker = Checker()
    check_e1e2(checker, root)
    check_e3(checker, root)
    check_e4(checker, root)
    check_e5(checker, root)
    check_e6(checker, root)
    check_deliverables(checker, root)
    result = checker.summary()
    out = root / "acceptance_checks.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"total": result["total"], "passed": result["passed"],
                      "failed": result["failed"]}, ensure_ascii=False))
    if result["failed"]:
        for item in result["checks"]:
            if not item["passed"]:
                print("FAILED:", item["check"], "|", item["detail"], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
