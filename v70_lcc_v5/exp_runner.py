# -*- coding: utf-8 -*-
"""Experiment drivers E1-E6 of the electricity-computing-carbon design.

Run from the repository root, e.g.::

    python -m v70_lcc_v5.exp_runner e1e2
    python -m v70_lcc_v5.exp_runner e3 --with-c --shard 0 --shards 4
    python -m v70_lcc_v5.exp_runner e4
    python -m v70_lcc_v5.exp_runner e5
    python -m v70_lcc_v5.exp_runner e6

Every run writes ``metrics.json`` (aggregate), ``slots.csv`` (hourly data-centre
load, batch execution and staged curtailment) and ``tasks.csv`` (per-task
execution) under ``results/v70_lcc_v5/<experiment>/...``.  Existing outputs are
skipped, so an interrupted batch can be restarted with the same command.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import time
import traceback
from pathlib import Path

import numpy as np

from . import abc
from .config import RESULTS_ROOT, default_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .runner import LOGGER, run_arm, setup_logging
from .scenario_public import build_a2_scenario

E1_DAY = "2023-03-27"          # curtailment-increasing diagnostic day
E2_DAY = "2023-12-19"          # curtailment-decreasing diagnostic day
A2_BASE = "a2_interface"


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _cfg(args):
    cfg = default_config()
    if getattr(args, "threads", None):
        cfg["solver"]["threads"] = int(args.threads)
    return cfg


def _finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _read_json(path):
    path = Path(path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8-sig")
        return
    columns = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _era5(cfg, date, energy_scale=1.0):
    return abc.prepare_scenario(
        build_era5_scenario(cfg, date, energy_scale=energy_scale))


def _a2(cfg, energy_scale=1.0):
    return abc.prepare_scenario(
        build_a2_scenario(cfg, name=A2_BASE, energy_scale=energy_scale))


def _day_rows(day, record):
    rows = []
    ref = record.get("reference") or {}
    rows.append({
        "day": day, "group": "reference", "failed": bool(ref.get("failed")),
        "curtailment_mwh": ref.get("curtailment_mwh"),
        "curtailment_candidate_mwh": None,
        "curtailment_feedback_mwh": None,
        "emissions_t": ref.get("emissions_t"),
        "batch_completion_rate": None,
        "tasks_on_time_rate": None,
        "ac_feasible": None,
        "fallback_count": None,
        "carbon_cap_t": ref.get("cap_t"),
        "carbon_cap_status": "not_applicable",
        "carbon_budget_overrun_t": None,
        "total_cost_cny": None,
        "runtime_s": ref.get("runtime_s"),
    })
    for group in sorted(record.get("groups", {})):
        item = record["groups"][group]
        rows.append({
            "day": day,
            "group": item.get("label", group),
            "failed": bool(item.get("failed")),
            "curtailment_mwh": item.get("curtailment_mwh"),
            "curtailment_candidate_mwh": item.get("curtailment_candidate_mwh"),
            "curtailment_feedback_mwh": item.get("curtailment_feedback_mwh"),
            "emissions_t": item.get("emissions_t"),
            "batch_completion_rate": item.get("batch_completion_rate"),
            "tasks_on_time_rate": item.get("tasks_on_time_rate"),
            "ac_feasible": item.get("ac_feasible"),
            "fallback_count": item.get("fallback_count"),
            "carbon_cap_t": ref.get("cap_t"),
            "carbon_cap_status": item.get("carbon_cap_status"),
            "carbon_budget_overrun_t": item.get("carbon_budget_overrun_t"),
            "total_cost_cny": item.get("total_cost_cny"),
            "runtime_s": item.get("runtime_s"),
        })
    return rows


def _complete(day_dir, groups):
    """True when every requested group already has a metrics.json on disk."""
    summary = Path(day_dir) / "day_summary.json"
    if not summary.exists():
        return False
    try:
        record = json.loads(summary.read_text(encoding="utf-8"))
    except Exception:
        return False
    for group in groups:
        item = (record.get("groups") or {}).get(group) or {}
        if item.get("failed") or item.get("curtailment_mwh") is None:
            return False
    return True


# --------------------------------------------------------------------------- #
# E1 / E2: diagnostic days
# --------------------------------------------------------------------------- #
def run_e1e2(args):
    cfg = _cfg(args)
    root = RESULTS_ROOT
    setup_logging(root / "logs" / "e1e2.log")
    groups = ("A", "B", "C")
    rows = []
    for label, experiment, day in (("E1", "E1_%s" % E1_DAY, E1_DAY),
                                   ("E2", "E2_%s" % E2_DAY, E2_DAY)):
        out = root / experiment
        LOGGER.info("=" * 78)
        LOGGER.info("%s diagnostic day %s", label, day)
        t0 = time.time()
        if _complete(out, groups) and not args.force:
            LOGGER.info("%s already complete; reusing", experiment)
            record = json.loads((out / "day_summary.json").read_text(encoding="utf-8"))
        else:
            scenario = _era5(cfg, day, energy_scale=cfg["abc_experiment"]["energy_scale"])
            record = abc.run_day(cfg, scenario, out, groups=groups,
                                 tag="%s %s" % (label, day))
        record["experiment"] = label
        record["day"] = day
        (out / "day_summary.json").write_text(
            json.dumps(abc._jsonable(record), ensure_ascii=False, indent=2),
            encoding="utf-8")
        rows.extend(_day_rows(day, record))
        LOGGER.info("%s finished in %.1f s", experiment, time.time() - t0)
    _write_csv(root / "E1E2_summary.csv", rows)
    print(json.dumps({"experiments": ["E1", "E2"], "rows": len(rows)},
                     ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# E3: 50-day paired main experiment
# --------------------------------------------------------------------------- #
def run_e3(args):
    cfg = _cfg(args)
    root = RESULTS_ROOT
    setup_logging(root / "logs" / ("e3_shard%d.log" % args.shard))
    groups = ["A", "B"] + (["C"] if args.with_c else [])
    dates = list(DATE_LIST)
    if args.limit:
        dates = dates[:args.limit]
    if args.date:
        dates = [d for d in dates if d in set(args.date)]
    shard_dates = [d for i, d in enumerate(dates) if i % args.shards == args.shard]
    out_root = root / "E3_50days"
    LOGGER.info("E3 shard %d/%d: %d days, groups=%s", args.shard, args.shards,
                len(shard_dates), groups)
    rows = []
    t_start = time.time()
    for idx, date in enumerate(shard_dates, 1):
        day_dir = out_root / date
        t0 = time.time()
        try:
            if _complete(day_dir, groups) and not args.force:
                record = json.loads((day_dir / "day_summary.json").read_text(
                    encoding="utf-8"))
                LOGGER.info("[%d/%d] %s reused", idx, len(shard_dates), date)
            else:
                scenario = _era5(cfg, date, energy_scale=cfg["abc_experiment"]["energy_scale"])
                record = abc.run_day(cfg, scenario, day_dir, groups=tuple(groups),
                                     tag=date)
        except Exception as exc:
            LOGGER.error("%s failed: %r\n%s", date, exc, traceback.format_exc())
            record = {"day": date, "failed": {"run": repr(exc)}, "groups": {},
                      "reference": {}}
            day_dir.mkdir(parents=True, exist_ok=True)
            (day_dir / "day_summary.json").write_text(
                json.dumps(abc._jsonable(record), ensure_ascii=False, indent=2),
                encoding="utf-8")
        record["experiment"] = "E3"
        rows.extend(_day_rows(date, record))
        elapsed = time.time() - t0
        done = record.get("groups", {})
        LOGGER.info("[%d/%d] %s %.0fs | %s", idx, len(shard_dates), date, elapsed,
                    {g: round((v or {}).get("curtailment_mwh") or 0, 2)
                     for g, v in done.items()})
        _write_csv(root / ("E3_summary_shard%d.csv" % args.shard), rows)
    _write_csv(root / ("E3_summary_shard%d.csv" % args.shard), rows)
    print(json.dumps({"experiment": "E3", "shard": args.shard,
                      "days": len(shard_dates), "rows": len(rows),
                      "elapsed_s": round(time.time() - t_start, 1)},
                     ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# E3 supplementary: 50-day feedback on/off paired comparison
# --------------------------------------------------------------------------- #
def run_e3_feedback(args):
    """Supplementary 50-day feedback-off arm (group C) for section 4.3.

    The design document only asks for the capacity-scan feedback comparison in
    E4.  This driver adds a paired normal-day feedback-off arm because the older
    batch driver (``v70_lcc_v3/v4.run_batch_b``) passed ``line_feedback=True`` to
    the ``no_line_feedback`` arm by mistake, so the historical "no difference on
    normal days" statement has to be re-measured rather than reused.
    """
    cfg = _cfg(args)
    root = RESULTS_ROOT
    setup_logging(root / "logs" / ("e3fb_shard%d.log" % args.shard))
    dates = list(DATE_LIST)
    if args.limit:
        dates = dates[:args.limit]
    shard_dates = [d for i, d in enumerate(dates) if i % args.shards == args.shard]
    out_root = root / "E3_50days"
    rows = []
    for idx, date in enumerate(shard_dates, 1):
        day_dir = out_root / date
        summary = _read_json(day_dir / "day_summary.json")
        if not summary:
            LOGGER.warning("skip %s: no day_summary yet", date)
            continue
        ref = summary.get("reference") or {}
        cap = ref.get("cap_t")
        if not _finite(cap):
            LOGGER.warning("skip %s: reference cap missing", date)
            continue
        arm_dir = day_dir / "C_full_linkage_feedback_off"
        payload = _read_json(arm_dir / "metrics.json")
        if payload is None or args.force:
            try:
                scenario = _era5(cfg, date,
                                 energy_scale=cfg["abc_experiment"]["energy_scale"])
                arm = run_arm(cfg, scenario, "C_full_linkage_feedback_off",
                              carbon_cap=float(cap), line_feedback=False,
                              carbon_budget=True, fixed_tasks=False)
                payload = abc.write_arm_outputs(
                    cfg, scenario, arm, arm_dir, group="C",
                    extra={"cap_t": float(cap), "E_ref_t": ref.get("E_ref_t"),
                           "line_feedback": False, "supplementary": True})
            except Exception as exc:
                LOGGER.error("%s feedback-off failed: %r", date, exc)
                rows.append({"day": date, "failed": True, "error": repr(exc)})
                _write_csv(root / ("E3_feedback_off_shard%d.csv" % args.shard), rows)
                continue
        metrics = (payload or {}).get("metrics") or {}
        rows.append({
            "day": date, "failed": bool((payload or {}).get("failed")),
            "cap_t": float(cap), "E_ref_t": ref.get("E_ref_t"),
            "curtailment_mwh": metrics.get("curtailment_mwh"),
            "curtailment_candidate_mwh": metrics.get("curtailment_candidate_mwh"),
            "curtailment_feedback_mwh": metrics.get("curtailment_feedback_mwh"),
            "emissions_t": metrics.get("emissions_t"),
            "batch_completion_rate": metrics.get("batch_completion_rate"),
            "tasks_on_time_rate": metrics.get("tasks_on_time_rate"),
            "ac_feasible": metrics.get("ac_feasible"),
            "fallback_count": metrics.get("fallback_count"),
            "carbon_cap_status": metrics.get("carbon_cap_status"),
            "line_feedback": False,
        })
        LOGGER.info("[%d/%d] %s feedback_off curtail %.2f MWh (cap %.1f)",
                    idx, len(shard_dates), date,
                    metrics.get("curtailment_mwh") or 0.0, float(cap))
        _write_csv(root / ("E3_feedback_off_shard%d.csv" % args.shard), rows)
    _write_csv(root / ("E3_feedback_off_shard%d.csv" % args.shard), rows)
    print(json.dumps({"experiment": "E3_feedback_off", "shard": args.shard,
                      "days": len(rows)}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# E4: line-capacity scan, feedback on vs off
# --------------------------------------------------------------------------- #
def e4_arm(tag, base_name, scale, out_root, cfg):
    """One capacity tier: feedback on (C) vs feedback off (C)."""
    base = build_a2_scenario(cfg, name="a2_interface", energy_scale=1.0) \
        if base_name.startswith("a2") else build_era5_scenario(cfg, "2023-01-04",
                                                              energy_scale=1.0)
    scenario = copy.deepcopy(base)
    scenario.net.rate = np.asarray(scenario.net.rate, dtype=float) * scale
    abc.prepare_scenario(scenario)
    scenario.metadata["line_rating_scale"] = scale
    out = Path(out_root) / tag
    # reference: fixed task, no budget, feedback on (cap calibration)
    t0 = time.time()
    ref = run_arm(cfg, scenario, "reference_fixed_task_no_budget", carbon_cap=None,
                  line_feedback=True, carbon_budget=False, fixed_tasks=True)
    if ref.get("failed"):
        return {"case": tag, "base": base_name, "line_scale": scale,
                "failed": True, "error": "reference infeasible"}, None
    eref = float(ref["metrics"]["emissions_t"])
    cap = eref * (1.0 - float(cfg["carbon"]["budget_reduction"]))
    abc.write_arm_outputs(cfg, scenario, ref, out / "reference", group="ref")
    rows = []
    for label, feedback in (("feedback_on", True), ("feedback_off", False)):
        arm_name = "C_full_linkage_" + label
        t1 = time.time()
        arm = run_arm(cfg, scenario, arm_name, carbon_cap=cap,
                      line_feedback=feedback, carbon_budget=True, fixed_tasks=False)
        runtime = time.time() - t1
        if arm.get("failed"):
            rows.append({"case": tag, "base": base_name, "line_scale": scale,
                         "arm": label, "failed": True, "error": arm.get("reason")})
            continue
        m = arm["metrics"]
        abc.write_arm_outputs(cfg, scenario, arm, out / label, group="C",
                              extra={"cap_t": cap, "E_ref_t": eref,
                                     "line_rating_scale": scale,
                                     "line_feedback": feedback})
        rows.append({
            "case": tag, "base": base_name, "line_scale": scale, "arm": label,
            "failed": False,
            "curtailment_mwh": m.get("curtailment_mwh"),
            "curtailment_candidate_mwh": m.get("curtailment_candidate_mwh"),
            "curtailment_feedback_mwh": m.get("curtailment_feedback_mwh"),
            "emissions_t": m.get("emissions_t"),
            "batch_completion_rate": m.get("batch_completion_rate"),
            "tasks_on_time_rate": m.get("tasks_on_time_rate"),
            "ac_feasible": m.get("ac_feasible"),
            "ac_final_insecure_slots": m.get("ac_final_insecure_slots"),
            "fallback_count": m.get("fallback_count"),
            "ac_candidate_violation_slots": m.get("ac_candidate_violation_slots"),
            "carbon_cap_t": cap, "E_ref_t": eref,
            "carbon_cap_status": m.get("carbon_cap_status"),
            "runtime_s": runtime,
        })
    return rows, {"case": tag, "base": base_name, "scale": scale,
                  "E_ref_t": eref, "cap_t": cap}


def run_e4(args):
    cfg = _cfg(args)
    root = RESULTS_ROOT
    setup_logging(root / "logs" / "e4.log")
    out_root = root / "E4_line_scan"
    scales = cfg["abc_experiment"]["e4_line_scales"]
    bases = cfg["abc_experiment"]["e4_bases"]
    rows = []
    for base_name in bases:
        for scale in scales:
            tag = "%s_L%03d" % (base_name, int(round(scale * 100)))
            LOGGER.info("E4 %s", tag)
            r, meta = e4_arm(tag, base_name, scale, out_root, cfg)
            if isinstance(r, dict):
                rows.append(r)
            else:
                rows.extend(r)
            _write_csv(out_root / "summary.csv", rows)
    _write_csv(out_root / "summary.csv", rows)
    print(json.dumps({"experiment": "E4", "rows": len(rows)}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# E5: carbon-budget toggle on the A2 case
# --------------------------------------------------------------------------- #
def _scenario_for(base, cfg, date=None):
    if base == A2_BASE:
        return _a2(cfg)
    return _era5(cfg, date)


def run_e5(args):
    cfg = _cfg(args)
    root = RESULTS_ROOT
    setup_logging(root / "logs" / "e5.log")
    out = root / "E5_carbon_budget" / "a2_interface"
    scenario = _a2(cfg)
    eref, cap, ref, _ = abc.carbon_cap_from_reference(cfg, scenario,
                                                      out_dir=out / "reference")
    if not np.isfinite(eref):
        raise RuntimeError("E5 reference arm failed")
    rows = []
    for label, budget in (("budget_on", True), ("budget_off", False)):
        arm = run_arm(cfg, scenario, "C_full_linkage_" + label,
                      carbon_cap=cap if budget else None,
                      line_feedback=True, carbon_budget=budget, fixed_tasks=False)
        if arm.get("failed"):
            rows.append({"case": "a2_interface", "arm": label, "failed": True,
                         "error": arm.get("reason")})
            continue
        m = arm["metrics"]
        abc.write_arm_outputs(cfg, scenario, arm, out / label, group="C",
                              extra={"cap_t": cap if budget else None,
                                     "E_ref_t": eref,
                                     "carbon_budget_enabled": budget})
        rows.append({
            "case": "a2_interface", "arm": label, "failed": False,
            "carbon_budget_enabled": budget,
            "curtailment_mwh": m.get("curtailment_mwh"),
            "curtailment_candidate_mwh": m.get("curtailment_candidate_mwh"),
            "curtailment_feedback_mwh": m.get("curtailment_feedback_mwh"),
            "emissions_t": m.get("emissions_t"),
            "budget_overrun_t": m.get("carbon_budget_overrun_t"),
            "carbon_cap_t": cap if budget else None,
            "carbon_cap_status": m.get("carbon_cap_status"),
            "batch_completion_rate": m.get("batch_completion_rate"),
            "tasks_on_time_rate": m.get("tasks_on_time_rate"),
            "ac_feasible": m.get("ac_feasible"),
            "fallback_count": m.get("fallback_count"),
            "total_cost_cny": m.get("total_cost_cny"),
            "E_ref_t": eref,
            "runtime_s": arm.get("runtime_s"),
        })
        LOGGER.info("E5 %s: curtail %.2f MWh, emissions %.1f t, status %s",
                    label, m.get("curtailment_mwh"), m.get("emissions_t"),
                    m.get("carbon_cap_status"))
    _write_csv(out / "summary.csv", rows)
    print(json.dumps({"experiment": "E5", "rows": len(rows)}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# E6: maximum wait-time boundary on the A2 case
# --------------------------------------------------------------------------- #
def run_e6(args):
    cfg = _cfg(args)
    root = RESULTS_ROOT
    setup_logging(root / "logs" / "e6.log")
    out_root = root / "E6_wait" / "a2_interface"
    base = build_a2_scenario(cfg, name="a2_interface", energy_scale=1.0)
    reduction = float(cfg["abc_experiment"]["e6_budget_reduction"])
    rows = []
    for wait in cfg["abc_experiment"]["e6_waits_h"]:
        scenario = copy.deepcopy(base)
        for task in scenario.tasks:
            task.deadline = min(int(scenario.slots) - 1, int(task.arrival) + int(wait))
        abc.prepare_scenario(scenario)
        scenario.metadata["max_wait_h"] = int(wait)
        out = out_root / ("wait%dh" % wait)
        t0 = time.time()
        ref = run_arm(cfg, scenario, "reference_fixed_task_no_budget", carbon_cap=None,
                      line_feedback=True, carbon_budget=False, fixed_tasks=True)
        if ref.get("failed"):
            rows.append({"case": "a2_interface", "max_wait_h": wait,
                         "failed": True, "error": "reference infeasible"})
            continue
        eref = float(ref["metrics"]["emissions_t"])
        cap = eref * (1.0 - reduction)
        abc.write_arm_outputs(cfg, scenario, ref, out / "reference", group="ref")
        arm = run_arm(cfg, scenario, "C_full_linkage_wait%dh" % wait,
                      carbon_cap=cap, line_feedback=True, carbon_budget=True,
                      fixed_tasks=False)
        if arm.get("failed"):
            rows.append({"case": "a2_interface", "max_wait_h": wait,
                         "failed": True, "error": arm.get("reason")})
            continue
        m = arm["metrics"]
        abc.write_arm_outputs(cfg, scenario, arm, out / "C_full_linkage", group="C",
                              extra={"cap_t": cap, "E_ref_t": eref,
                                     "budget_reduction": reduction,
                                     "max_wait_h": wait})
        rows.append({
            "case": "a2_interface", "max_wait_h": wait, "failed": False,
            "budget_reduction": reduction, "carbon_cap_t": cap, "E_ref_t": eref,
            "curtailment_mwh": m.get("curtailment_mwh"),
            "curtailment_candidate_mwh": m.get("curtailment_candidate_mwh"),
            "curtailment_feedback_mwh": m.get("curtailment_feedback_mwh"),
            "emissions_t": m.get("emissions_t"),
            "batch_completion_rate": m.get("batch_completion_rate"),
            "tasks_on_time_rate": m.get("tasks_on_time_rate"),
            "batch_dropped_mwh": m.get("batch_dropped_mwh"),
            "ac_feasible": m.get("ac_feasible"),
            "ac_final_insecure_slots": m.get("ac_final_insecure_slots"),
            "fallback_count": m.get("fallback_count"),
            "carbon_cap_status": m.get("carbon_cap_status"),
            "scheduling_feasible": (not m.get("failure_fallback_slots")
                                    and m.get("ac_feasible") is True),
            "total_cost_cny": m.get("total_cost_cny"),
            "runtime_s": time.time() - t0,
        })
        LOGGER.info("E6 wait %dh: curtail %.2f MWh, on-time %.3f, AC %s",
                    wait, m.get("curtailment_mwh"), m.get("tasks_on_time_rate"),
                    m.get("ac_feasible"))
        _write_csv(out_root / "summary.csv", rows)
    _write_csv(out_root / "summary.csv", rows)
    print(json.dumps({"experiment": "E6", "rows": len(rows)}, ensure_ascii=False))
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("e1e2", help="diagnostic days 2023-03-27 and 2023-12-19")
    p.add_argument("--force", action="store_true")
    p.add_argument("--threads", type=int, default=0)
    p.set_defaults(func=run_e1e2)

    p = sub.add_parser("e3", help="50-day paired A/B main experiment")
    p.add_argument("--with-c", action="store_true", help="also run group C (supplementary)")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--date", nargs="*", default=None)
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=run_e3)

    p = sub.add_parser("e4", help="line-capacity scan, feedback on vs off")
    p.add_argument("--threads", type=int, default=0)
    p.set_defaults(func=run_e4)

    p = sub.add_parser("e3fb", help="supplementary 50-day feedback-off arm")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=run_e3_feedback)

    p = sub.add_parser("e5", help="carbon-budget toggle on the A2 case")
    p.add_argument("--threads", type=int, default=0)
    p.set_defaults(func=run_e5)

    p = sub.add_parser("e6", help="maximum wait-time boundary on the A2 case")
    p.add_argument("--threads", type=int, default=0)
    p.set_defaults(func=run_e6)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
