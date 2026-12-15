# -*- coding: utf-8 -*-
"""Milestone-2 paper experiment batch runner.

Usage examples
--------------
    python -m v70_lcc_v4.run_paper_experiments --experiments exp1 --workers 2
    python -m v70_lcc_v4.run_paper_experiments --experiments exp2,exp3 --workers 6
    python -m v70_lcc_v4.run_paper_experiments --experiments all --workers 6
    python -m v70_lcc_v4.run_paper_experiments --exp exp5_ieee14_5dc --workers 2

Experiments
-----------
exp1_main        : IEEE14 base + stress, M0-M4 full ablation (full study dirs,
                   verified by acceptance.py).
exp2_sensitivity : IEEE14 base, M1/M3/M4; four sweeps (south-corridor branch
                   capacity, carbon price, batch delay x migratable share,
                   renewable penetration).
exp3_risk_50d    : 50 frozen ERA5 days, M1/M2/M4/M5 (AR(1) renewable forecast
                   error on; WGAN-guided risk-aware reserve for M5), aggregated
                   mean / median / P95 / CVaR95 / completion.
exp4_ieee39      : IEEE39 base + stress, M1/M3/M4, threads=1 and MIPGap=1e-3,
                   verified by acceptance.py.
exp5_ieee14_5dc  : IEEE14 five-data-centre total-conservation split of the
                   exp1_main 3-DC system; base M0-M4, stress M1/M3/M4 and
                   stress_matched M1/M3/M4 (the 21-task workload-matched
                   congested case), all verified by acceptance.py.
                   ``configs/base_5dc.json``, ``configs/stress_5dc.json`` and
                   ``configs/stress_5dc_matched.json`` share the exp1_main grid
                   boundary, so exp1_main vs exp5 isolates data-centre
                   granularity; ``--exp exp5_stress_matched`` runs only the new
                   matched study and reuses the published base/stress results.

Every run writes its own metrics/runtime evidence; each experiment writes a
summary.csv, an acceptance-style check JSON and is subject to the Milestone-2
gate (0 final AC violations, no NaN, no missing rows).
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import os
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from .acceptance import verify as acceptance_verify
from .config import MODE_SPECS, load_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .model import SolveInputs, solve_horizon
from .runner import (SUMMARY_COLUMNS, _runtime_row, _slot_rows, _summary_row,
                     apply_risk_aware_reserve, resolve_carbon_plan, run_arm,
                     run_study, setup_logging, write_csv, write_json)
from .scenario import build_scenario

PACKAGE = "v70_lcc_v4"
ROOT = Path(__file__).resolve().parents[1]
OUT_ROOT = ROOT / "results" / "paper_final"
CFG14_BASE = ROOT / "v70_lcc_v4" / "configs" / "base.json"
CFG14_STRESS = ROOT / "v70_lcc_v4" / "configs" / "stress.json"
CFG39_BASE = ROOT / "v70_lcc_v4" / "configs" / "ieee39_base.json"
CFG39_STRESS = ROOT / "v70_lcc_v4" / "configs" / "ieee39_stress.json"
CFG5DC_BASE = ROOT / "v70_lcc_v4" / "configs" / "base_5dc.json"
CFG5DC_STRESS = ROOT / "v70_lcc_v4" / "configs" / "stress_5dc.json"
CFG5DC_STRESS_MATCHED = ROOT / "v70_lcc_v4" / "configs" / "stress_5dc_matched.json"

EXP2_MODES = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
EXP3_MODES = ["M1_fixed_task", "M2_no_carbon", "M4_linked", "M5_risk_aware"]
EXP4_MODES = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
EXP5_MODES = ["M0_benchmark", "M1_fixed_task", "M2_no_carbon", "M3_no_ac_fb",
              "M4_linked"]
EXP5_STRESS_MODES = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
# exp5 case -> (config path, modes).  ``stress_matched`` is the 21-task
# workload-matched congested case (same grid boundary as ``stress``).
EXP5_STUDIES = {
    "base": (CFG5DC_BASE, EXP5_MODES),
    "stress": (CFG5DC_STRESS, EXP5_STRESS_MODES),
    "stress_matched": (CFG5DC_STRESS_MATCHED, EXP5_STRESS_MODES),
}
CASE_LABEL = {"base": "IEEE14-base", "stress": "IEEE14-stress",
              "ieee39_base": "IEEE39-base", "ieee39_stress": "IEEE39-stress",
              "5dc_base": "IEEE14-5DC-base", "5dc_stress": "IEEE14-5DC-stress",
              "5dc_stress_matched": "IEEE14-5DC-stress-matched"}

# ``--experiments`` names and their shorthand aliases (``--exp`` accepts both).
EXPERIMENT_ALIASES = {
    "exp1": "exp1", "exp1_main": "exp1",
    "exp2": "exp2", "exp2_sensitivity": "exp2",
    "exp3": "exp3", "exp3_risk_50d": "exp3",
    "exp4": "exp4", "exp4_ieee39": "exp4",
    "exp5": "exp5", "exp5_ieee14_5dc": "exp5",
    "exp5_stress_matched": "exp5_matched",
    "exp5_5dc_stress_matched": "exp5_matched",
}


# --------------------------------------------------------------------------- #
# config helpers
# --------------------------------------------------------------------------- #
def _deep_merge(dst, patch):
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            _deep_merge(dst[key], value)
        else:
            dst[key] = copy.deepcopy(value)
    return dst


def _cfg(path, overrides=None):
    cfg = load_config(str(path))
    if overrides:
        _deep_merge(cfg, overrides)
    return cfg


def _gurobi_log_path(path):
    """Gurobi's LogFile cannot open absolute Unicode paths on this host.

    Use a path relative to the current working directory (the repository root),
    which is what the single-study CLI does as well.
    """
    try:
        return os.path.relpath(str(path))
    except ValueError:  # pragma: no cover - different drive on Windows
        return str(path)


def _study_job(args):
    """Run a complete study directory (manifest/summary/acceptance-ready)."""
    tag, cfg_path, overrides, modes, out_dir, benchmark = args
    out_dir = Path(out_dir)
    setup_logging(out_dir / "logs" / "run.log")
    cfg = _cfg(cfg_path, overrides)
    cfg["_config_path"] = str(cfg_path)
    cfg["_gurobi_log"] = _gurobi_log_path(out_dir / "logs" / "gurobi.log")
    try:
        run_study(cfg, out_dir, modes=modes, run_benchmark_flag=bool(benchmark),
                  run_id=out_dir.name)
        report = acceptance_verify(str(out_dir))
        return {"tag": tag, "output_dir": str(out_dir), "ok": bool(report["passed"]),
                "errors": report["errors"], "warnings": report["warnings"]}
    except Exception as exc:  # pragma: no cover - surfaced in the report
        return {"tag": tag, "output_dir": str(out_dir), "ok": False,
                "errors": ["%s: %s" % (type(exc).__name__, exc)],
                "traceback": traceback.format_exc()}


def _arm_rows(cfg, scenario, modes, out_dir, m0_emissions=None):
    """Run several arms on one scenario and persist per-arm evidence."""
    out_dir = Path(out_dir)
    rows = []
    runtimes = []
    for mode in modes:
        spec = MODE_SPECS[mode]
        plan = resolve_carbon_plan(cfg, m0_emissions,
                                   use_carbon=spec["carbon_constraint"])
        cap = plan["cap_t"] if spec["carbon_constraint"] else None
        price = plan["carbon_price_cny_per_t"] if spec["carbon_constraint"] else 0.0
        arm_dir = out_dir / mode
        arm_dir.mkdir(parents=True, exist_ok=True)
        arm = run_arm(cfg, scenario, mode, carbon_cap=cap,
                      line_feedback=spec["line_feedback"],
                      carbon_budget=(cap is not None),
                      fixed_tasks=spec["fixed_tasks"],
                      carbon_signal=spec["carbon_signal"],
                      carbon_price_cny_per_t=price,
                      carbon_scope=plan["scope"],
                      risk_reserve=spec["risk_reserve"],
                      mode_name=mode, carbon_meta=plan, flags=spec)
        if arm.get("failed"):
            return {"ok": False, "error": "%s failed: %s" % (mode, arm.get("reason")),
                    "rows": rows, "runtimes": runtimes}
        write_json(arm_dir / "metrics.json", arm["metrics"])
        write_json(arm_dir / "runtime_metrics.json", arm.get("runtime") or {})
        write_csv(arm_dir / "slots.csv", _slot_rows(arm))
        rows.append(arm["metrics"])
        runtimes.append(arm.get("runtime") or {})
    return {"ok": True, "rows": rows, "runtimes": runtimes}


def _point_job(args):
    """exp2 worker: one sweep point, several arms on one synthetic scenario."""
    tag, cfg_path, overrides, modes, out_dir = args
    out_dir = Path(out_dir)
    cfg = _cfg(cfg_path, overrides)
    cfg.setdefault("solver", {})
    cfg["solver"].setdefault("threads", 1)      # one solve thread per worker
    scenario = build_scenario(cfg, "exp2_" + tag, seed=cfg["seed"])
    started = time.time()
    res = _arm_rows(cfg, scenario, modes, out_dir)
    res.update({"tag": tag, "output_dir": str(out_dir),
                "runtime_s": time.time() - started})
    return res


def _day_job(args):
    """exp3 worker: one ERA5 day, M1/M2/M4/M5."""
    tag, date, overrides, modes, out_dir, mip_gap = args
    out_dir = Path(out_dir)
    cfg = _cfg(CFG14_BASE, overrides)
    cfg.setdefault("solver", {})
    cfg["solver"]["mip_gap"] = float(mip_gap)
    cfg["solver"].setdefault("threads", 1)      # one solve thread per worker
    scenario = build_era5_scenario(cfg, date, forecast_error=True)
    write_json(out_dir / "scenario_metadata.json", scenario.metadata)
    started = time.time()
    res = _arm_rows(cfg, scenario, modes, out_dir)
    res.update({"tag": tag, "date": date, "output_dir": str(out_dir),
                "runtime_s": time.time() - started})
    return res


# --------------------------------------------------------------------------- #
# exp1 / exp4 full study runs
# --------------------------------------------------------------------------- #
def run_exp1(workers):
    base_out = OUT_ROOT / "exp1_main"
    jobs = []
    for case, path in (("base", CFG14_BASE), ("stress", CFG14_STRESS)):
        overrides = {"experiment": {"modes": ["M0_benchmark", "M1_fixed_task",
                                              "M2_no_carbon", "M3_no_ac_fb",
                                              "M4_linked"]},
                     "solver": {"threads": 1}}
        jobs.append(("%s/%s" % ("exp1_main", case), str(path), overrides,
                     ["M0_benchmark", "M1_fixed_task", "M2_no_carbon",
                      "M3_no_ac_fb", "M4_linked"], str(base_out / case), True))
    return _run_study_jobs(jobs, workers, base_out)


def run_exp4(workers):
    base_out = OUT_ROOT / "exp4_ieee39"
    jobs = []
    for case, path in (("base", CFG39_BASE), ("stress", CFG39_STRESS)):
        overrides = {"experiment": {"modes": EXP4_MODES},
                     "solver": {"threads": 1, "mip_gap": 1e-3}}
        jobs.append(("exp4_ieee39/%s" % case, str(path), overrides,
                     EXP4_MODES, str(base_out / case), False))
    return _run_study_jobs(jobs, workers, base_out)


def run_exp5(workers, cases=None):
    """IEEE14 five-data-centre split of exp1_main.

    ``cases`` selects which study directories are (re)run; the default is all
    three.  ``base``     : M0-M4, conserved 30-task split.
    ``stress``   : M1/M3/M4, tightened south corridor, conserved 30-task split.
    ``stress_matched`` : M1/M3/M4, same tightened corridor, but the 21 batch
                   tasks of the frozen 3-DC ``exp1_main/stress`` case
                   (4/5/4/4/4 per site), so congested 3-DC vs 5-DC compares
                   equal work volumes.

    The 5-DC configs are the total-conservation re-partition of the frozen
    3-DC system (see :mod:`v70_lcc_v4.config`), so this experiment changes only
    data-centre granularity/siting, never the grid boundary.  Solver settings
    are frozen at MIPGap=1e-3 and threads=1 inside the config files.
    """
    wanted = list(EXP5_STUDIES) if cases is None else list(cases)
    unknown = [c for c in wanted if c not in EXP5_STUDIES]
    if unknown:
        raise SystemExit("unknown exp5 case(s) %r; known: %s"
                         % (unknown, ", ".join(EXP5_STUDIES)))
    base_out = OUT_ROOT / "exp5_ieee14_5dc"
    jobs = []
    for case in wanted:
        path, modes = EXP5_STUDIES[case]
        overrides = {"experiment": {"modes": modes},
                     "solver": {"threads": 1, "mip_gap": 1e-3}}
        benchmark = "M0_benchmark" in modes
        jobs.append(("exp5_ieee14_5dc/%s" % case, str(path), overrides,
                     modes, str(base_out / case), benchmark))
    # merge_existing keeps the already-published base / stress rows in the
    # experiment-level summary, runtime table and gate when only one case is run
    return _run_study_jobs(jobs, workers, base_out, merge_existing=True)


def _run_study_jobs(jobs, workers, base_out, merge_existing=False):
    base_out.mkdir(parents=True, exist_ok=True)
    results = []
    with ProcessPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
        futures = [pool.submit(_study_job, job) for job in jobs]
        for fut in as_completed(futures):
            res = fut.result()
            results.append(res)
            print("[study] %-24s ok=%s %s" % (res["tag"], res["ok"],
                                              "; ".join(res["errors"])[:160]))
    new_tags = {res["tag"] for res in results}
    rows = []
    runtimes = []
    if merge_existing:
        rows = [row for row in _load_summary(base_out / "summary.csv")
                if row.get("run") not in new_tags] if (base_out / "summary.csv").exists() else []
        rt_csv = base_out / "runtime_metrics.csv"
        runtimes = [row for row in _load_summary(rt_csv)
                    if row.get("run") not in new_tags] if rt_csv.exists() else []
    for res in sorted(results, key=lambda r: r["tag"]):
        tdir = Path(res["output_dir"])
        sfile = tdir / "summary.csv"
        if sfile.exists():
            with open(sfile, "r", encoding="utf-8-sig") as handle:
                for row in csv.DictReader(handle):
                    row["run"] = res["tag"]
                    rows.append(row)
        rt = tdir / "runtime_metrics.json"
        if rt.exists():
            payload = json.loads(rt.read_text(encoding="utf-8"))
            for t in payload.get("table", []):
                t["run"] = res["tag"]
                runtimes.append(t)
    if merge_existing:
        rows.sort(key=lambda row: (row.get("run") or "", row.get("mode") or ""))
        runtimes.sort(key=lambda row: (row.get("run") or "", row.get("mode") or ""))
    _write_summary(base_out, rows, runtimes)
    passed = all(r["ok"] for r in results)
    gate_path = base_out / "gate.json"
    runs = list(results)
    if merge_existing and gate_path.exists():
        try:
            existing = json.loads(gate_path.read_text(encoding="utf-8"))
            kept = [r for r in existing.get("runs", []) if r.get("tag") not in new_tags]
            runs = kept + runs
            runs.sort(key=lambda r: r.get("tag") or "")
        except (ValueError, OSError):  # pragma: no cover - corrupted file
            runs = list(results)
        passed = passed and all(bool(r.get("ok")) for r in runs)
    write_json(gate_path, {"passed": passed, "runs": runs})
    return {"passed": passed, "runs": runs}


# --------------------------------------------------------------------------- #
# exp2 sensitivity
# --------------------------------------------------------------------------- #
def exp2_points():
    cfg = _cfg(CFG14_BASE)
    stress = _cfg(CFG14_STRESS)
    base_rate = [float(x) for x in cfg["network"]["branch_rating_mva"]]
    stress_rate = [float(x) for x in stress["network"]["branch_rating_mva"]]
    corridor = [i for i, (a, b) in enumerate(zip(base_rate, stress_rate))
                if abs(a - b) > 1e-9]
    points = []
    for factor in (1.0, 0.9, 0.8, 0.7, 0.6):
        rate = [v * factor if i in corridor else v
                for i, v in enumerate(base_rate)]
        points.append({"sweep": "branch_capacity", "value": factor,
                       "label": "x%.1f" % factor,
                       "overrides": {"network": {"branch_rating_mva": rate}}})
    for price in (0.0, 50.0, 100.0, 150.0, 200.0, 300.0):
        points.append({"sweep": "carbon_price", "value": price,
                       "label": "%.0f CNY/t" % price,
                       "overrides": {"carbon": {"carbon_price_cny_per_t": price}}})
    for delay in (2, 4, 6, 8):
        for share in (0.0, 0.2, 0.5, 0.8, 1.0):
            points.append({
                "sweep": "delay_migratable", "value": "%d|%.1f" % (delay, share),
                "label": "maxdelay=%d h, migratable=%.0f%%" % (delay, 100 * share),
                "overrides": {"workload": {
                    "batch_delay_range": [2, int(delay)],
                    "batch_migratable_share": float(share)}}})
    # renewable penetration: scale all capacities relative to the base day
    scenario = build_scenario(cfg, "exp2_pen", seed=cfg["seed"])
    load_mwh = float(scenario.metadata["total_system_load_mwh"])
    ren_mwh = float(scenario.metadata["total_renewable_available_mwh"])
    base_pen = ren_mwh / load_mwh
    for target in (0.2, 0.4, 0.6, 0.8):
        scale = target / base_pen
        ren = copy.deepcopy(cfg["renewables"])
        for spec in ren:
            spec["capacity_mw"] = float(spec["capacity_mw"]) * scale
        points.append({"sweep": "renewable_penetration", "value": target,
                       "label": "%.0f%%" % (100 * target),
                       "overrides": {"renewables": ren}})
    return points


def _infeasibility_probes():
    """Evidence that zero/one-hour deadline slack is infeasible, not skipped."""
    cfg = _cfg(CFG14_BASE)
    cfg.setdefault("solver", {})["threads"] = 1
    probes = []
    for delay in (0, 1):
        probe_cfg = copy.deepcopy(cfg)
        probe_cfg["workload"]["batch_delay_range"] = [0, delay]
        scenario = build_scenario(probe_cfg, "probe_delay_%d" % delay,
                                  seed=probe_cfg["seed"])
        inp = SolveInputs(
            mode="da", horizon=list(range(scenario.slots)),
            task_remaining={t.task_id: t.energy_mwh for t in scenario.tasks},
            task_earliest={t.task_id: t.arrival for t in scenario.tasks},
            use_forecast=True, time_limit=120.0, mip_gap=1e-4, threads=1)
        res = solve_horizon(probe_cfg, scenario, inp)
        probes.append({
            "max_delay_h": delay, "feasible": bool(res.feasible),
            "status": res.status,
            "note": ("the frozen IEEE14 server-capacity template cannot serve the "
                     "batch set with zero/one-hour deadline slack; the sensitivity "
                     "scan therefore covers the feasible 2-8 h range")})
    return probes


def run_exp2(workers):
    base_out = OUT_ROOT / "exp2_sensitivity"
    base_out.mkdir(parents=True, exist_ok=True)
    points = exp2_points()
    jobs = []
    for i, point in enumerate(points):
        tag = "%02d_%s_%s" % (i, point["sweep"], point["label"].replace(" ", "").replace("%", "pct").replace(",", "_").replace("/", ""))
        jobs.append((tag, str(CFG14_BASE), point["overrides"], EXP2_MODES,
                     str(base_out / "points" / tag)))
    rows = []
    runtimes = []
    failures = []
    with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_point_job, job): job for job in jobs}
        done = 0
        for fut in as_completed(futures):
            res = fut.result()
            done += 1
            if not res.get("ok"):
                failures.append({"tag": res.get("tag"), "error": res.get("error")})
                print("[exp2] %-44s FAILED %s" % (res.get("tag"), res.get("error")))
                continue
            for row, rt in zip(res["rows"], res["runtimes"]):
                row = dict(row)
                row["point"] = res["tag"]
                row["runtime_s"] = res.get("runtime_s")
                rows.append(row)
                rt = dict(rt)
                rt["point"] = res["tag"]
                runtimes.append(rt)
            if done % 10 == 0 or done == len(jobs):
                print("[exp2] %d/%d points done" % (done, len(jobs)))
    _write_summary(base_out, rows, runtimes, key="point")
    gate = _summary_gate(rows, key="point")
    gate["failed_points"] = failures
    gate["infeasibility_probes"] = _infeasibility_probes()
    probe_ok = all(not p["feasible"] for p in gate["infeasibility_probes"])
    gate["probes_as_expected"] = bool(probe_ok)
    gate["passed"] = bool(gate["passed"] and not failures and probe_ok)
    write_json(base_out / "gate.json", gate)
    return gate


# --------------------------------------------------------------------------- #
# exp3 50-day risk evaluation
# --------------------------------------------------------------------------- #
def run_exp3(workers, mip_gap=1e-3):
    base_out = OUT_ROOT / "exp3_risk_50d"
    base_out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for date in DATE_LIST:
        tag = "day_" + date.replace("-", "")
        jobs.append((tag, date, {"solver": {"mip_gap": float(mip_gap)}},
                     EXP3_MODES, str(base_out / "days" / tag), mip_gap))
    rows = []
    runtimes = []
    failures = []
    with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_day_job, job): job for job in jobs}
        done = 0
        for fut in as_completed(futures):
            res = fut.result()
            done += 1
            if not res.get("ok"):
                failures.append({"tag": res.get("tag"), "error": res.get("error")})
                print("[exp3] %-12s FAILED %s" % (res.get("tag"), res.get("error")))
                continue
            for row, rt in zip(res["rows"], res["runtimes"]):
                row = dict(row)
                row["day"] = res["date"]
                row["runtime_s"] = res.get("runtime_s")
                rows.append(row)
                rt = dict(rt)
                rt["day"] = res["date"]
                runtimes.append(rt)
            if done % 10 == 0 or done == len(jobs):
                print("[exp3] %d/%d days done" % (done, len(jobs)))
    _write_summary(base_out, rows, runtimes, key="day")
    gate = _summary_gate(rows, key="day")
    gate["failed_days"] = failures
    gate["passed"] = bool(gate["passed"] and not failures)
    stats = _risk_stats(rows)
    write_json(base_out / "risk_stats.json", stats)
    gate["risk_stats"] = stats
    write_json(base_out / "gate.json", gate)
    return gate


def _risk_stats(rows):
    """Mean / median / P95 / CVaR95 / completion per mode over the 50 days."""
    metrics = ["total_cost_cny", "emissions_t", "curtailment_mwh",
               "dc_carbon_responsibility_t", "batch_completion_rate",
               "sla_penalty_cny", "dc_green_matching_rate"]
    out = {}
    for mode in EXP3_MODES:
        sel = [r for r in rows if r.get("mode") == mode]
        if not sel:
            continue
        entry = {"n_days": len(sel)}
        for key in metrics:
            vals = np.array([float(r[key]) for r in sel
                             if r.get(key) not in ("", None)], dtype=float)
            if vals.size == 0:
                continue
            entry[key] = {
                "mean": float(vals.mean()),
                "median": float(np.median(vals)),
                "p95": float(np.percentile(vals, 95)),
                "cvar95": float(_cvar95(vals)),
            }
        entry["ac_insecure_days"] = int(sum(
            1 for r in sel if int(float(r.get("ac_final_insecure_slots") or 0)) > 0))
        entry["sla_met_days"] = int(sum(1 for r in sel if r.get("sla_status") == "met"))
        out[mode] = entry
    return out


def _cvar95(values):
    values = np.sort(np.asarray(values, dtype=float))
    tail = values[int(math.floor(0.95 * (len(values) - 1))):]
    return float(tail.mean()) if tail.size else float("nan")


# --------------------------------------------------------------------------- #
# aggregation / gates
# --------------------------------------------------------------------------- #
def _write_summary(base_out, rows, runtimes, key="run"):
    cols = list(SUMMARY_COLUMNS)
    extra = [key]
    for name in (key, "run", "point", "day", "sweep", "value", "label"):
        if name in cols or name in extra:
            continue
        if rows and name in rows[0]:
            extra.append(name)
    columns = extra + [c for c in cols if c not in extra]
    write_csv(base_out / "summary.csv", rows, columns)
    if runtimes:
        rt_cols = ["mode", key] + [k for k in runtimes[0].keys()
                                   if k not in ("mode", key)]
        write_csv(base_out / "runtime_metrics.csv", runtimes, rt_cols)
    # combined runtime_metrics.json for the experiment
    table = []
    for rt in runtimes:
        table.append(_runtime_row(rt.get("mode", "?"), rt))
    total = sum(float(r.get("runtime_s") or 0.0) for r in runtimes)
    write_json(base_out / "runtime_metrics.json", {
        "package_version": PACKAGE, "case_name": key,
        "n_runs": len(table), "total_runtime_s": total,
        "table": table})


def _summary_gate(rows, key):
    errors = []
    for row in rows:
        mode = row.get("mode", "?")
        rid = row.get(key, "?")
        try:
            insecure = int(float(row.get("ac_final_insecure_slots") or 0))
        except (TypeError, ValueError):
            insecure = -1
        if insecure != 0:
            errors.append("%s/%s: ac_final_insecure_slots=%s" % (rid, mode, insecure))
        for col in ("curtailment_mwh", "emissions_t", "total_cost_cny",
                    "batch_completion_rate", "renewable_available_mwh"):
            try:
                val = float(row.get(col))
            except (TypeError, ValueError):
                errors.append("%s/%s: missing/non-numeric %s" % (rid, mode, col))
                continue
            if math.isnan(val) or math.isinf(val):
                errors.append("%s/%s: NaN/Inf %s" % (rid, mode, col))
    return {"passed": not errors, "errors": errors, "n_rows": len(rows)}


def _load_summary(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _normalize_experiment_names(text):
    """Map ``--experiments``/``--exp`` values (canonical or shorthand) to keys."""
    raw = str(text).strip()
    if raw.lower() == "all":
        return ["exp1", "exp2", "exp3", "exp4", "exp5"]
    names = []
    for chunk in raw.split(","):
        key = chunk.strip()
        if not key:
            continue
        if key not in EXPERIMENT_ALIASES:
            raise SystemExit("unknown experiment %r; known: %s (or 'all')"
                             % (key, ", ".join(sorted(EXPERIMENT_ALIASES))))
        mapped = EXPERIMENT_ALIASES[key]
        if mapped not in names:
            names.append(mapped)
    return names


def merge_gate(base_out, report, names):
    """Merge one run's report into the experiment-level Milestone-2 gate.

    Running a single experiment (e.g. ``exp5``) must never delete the frozen
    pass records of the experiment directories that were produced earlier, so
    the gate file is updated entry-by-entry instead of being replaced.
    """
    gate_path = Path(base_out) / "milestone2_gate.json"
    merged = {}
    if gate_path.exists():
        try:
            existing = json.loads(gate_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                merged = dict(existing)
        except (ValueError, OSError):  # pragma: no cover - corrupted file
            merged = {}
    for key, value in report.items():
        if key in ("passed", "total_runtime_s", "last_run"):
            continue
        previous = merged.get(key)
        if (isinstance(previous, dict) and isinstance(value, dict)
                and isinstance(previous.get("runs"), list)
                and isinstance(value.get("runs"), list)):
            # nested study entries (exp5 base / stress / stress_matched) are
            # merged per run tag instead of replaced, so running only one case
            # keeps the pass records of the other cases
            by_tag = {}
            for run in previous["runs"]:
                by_tag[run.get("tag")] = run
            for run in value["runs"]:
                by_tag[run.get("tag")] = run
            runs = [by_tag[tag] for tag in sorted(by_tag)]
            merged[key] = {"passed": all(bool(r.get("ok")) for r in runs),
                           "runs": runs}
        else:
            merged[key] = value
    merged["last_run"] = {"experiments": list(names),
                          "total_runtime_s": report.get("total_runtime_s"),
                          "passed": report.get("passed")}
    merged["total_runtime_s"] = (merged.get("total_runtime_s")
                                 or report.get("total_runtime_s"))
    merged["passed"] = all(
        bool(value.get("passed")) for key, value in merged.items()
        if key not in ("last_run", "total_runtime_s") and isinstance(value, dict)
        and "passed" in value)
    write_json(gate_path, merged)
    return merged


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--experiments", "--exp", dest="experiments",
                        default="exp1",
                        help="comma list: exp1,exp2,exp3,exp4,exp5, their full "
                             "names (exp1_main, exp5_ieee14_5dc, ...) or 'all'")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--mip-gap", type=float, default=1e-3,
                        help="MIPGap for exp3/exp4/exp5 (default 1e-3)")
    args = parser.parse_args(argv)
    names = _normalize_experiment_names(args.experiments)
    started = time.time()
    report = {}
    if "exp1" in names:
        report["exp1_main"] = run_exp1(args.workers)
    if "exp2" in names:
        report["exp2_sensitivity"] = run_exp2(args.workers)
    if "exp3" in names:
        report["exp3_risk_50d"] = run_exp3(args.workers, mip_gap=args.mip_gap)
    if "exp4" in names:
        report["exp4_ieee39"] = run_exp4(args.workers)
    if "exp5" in names:
        report["exp5_ieee14_5dc"] = run_exp5(args.workers)
    elif "exp5_matched" in names:
        # only the new 21-task matched study; base / stress results are reused
        report["exp5_ieee14_5dc"] = run_exp5(args.workers, cases=["stress_matched"])
    report["total_runtime_s"] = time.time() - started
    report["passed"] = all(bool(v.get("passed")) for v in report.values()
                           if isinstance(v, dict))
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    merged = merge_gate(OUT_ROOT, report, names)
    print(json.dumps({"passed": report["passed"],
                      "gate_passed": merged["passed"],
                      "total_runtime_s": round(report["total_runtime_s"], 1)},
                     ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
