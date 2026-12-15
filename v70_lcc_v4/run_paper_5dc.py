# -*- coding: utf-8 -*-
"""Independent *pure 5-DC* paper experiment matrix (IEEE14 5-DC + IEEE39 6-DC).

Everything is written under ``results/paper_5dc`` and nothing under
``results/paper_final`` is read-modify-written: the frozen 3-DC / IEEE39
delivery is only ever *read* (to copy already-verified study directories).

Matrix
------
exp1_5dc             : IEEE14 five-data-centre base + stress study dirs copied
                       verbatim from ``paper_final/exp5_ieee14_5dc`` (M0-M4 on
                       the regular day, M1/M3/M4 on the congested day; zero
                       re-solve) and re-verified with ``acceptance.py``.
exp2_5dc_sensitivity : the *same* four-dimensional grid as ``exp2_sensitivity``
                       (south-corridor capacity x1.0-0.6, carbon price 0-300,
                       delay 2-8 h x migratable share, renewable penetration
                       20-80%, plus the 0/1 h infeasibility probes) executed on
                       the 5-DC configuration: 35 points x M1/M3/M4 = 105 runs.
exp3_5dc_risk_50d    : the 50 frozen ERA5 days with AR(1) forecast error on the
                       5-DC configuration: 50 days x M1/M2/M4/M5 = 200 runs.
exp4_ieee39          : IEEE39 6-DC base + stress copied from
                       ``paper_final/exp4_ieee39`` as the scalability check.

Every experiment supports ``--resume`` (finished points/days are skipped and
their rows rebuilt from disk) and parallel ``--workers``.  ``finalize`` writes
``acceptance_summary.{json,md}`` and ``completeness_check.{json,md}`` next to
the experiment directories.

Usage
-----
    python -m v70_lcc_v4.run_paper_5dc --experiments all --workers 10
    python -m v70_lcc_v4.run_paper_5dc --experiments exp2,exp3 --workers 10 --resume
    python -m v70_lcc_v4.run_paper_5dc --experiments exp1,exp4 --workers 1
    python -m v70_lcc_v4.run_paper_5dc --experiments finalize
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from .acceptance import verify as acceptance_verify
from .config import build_5dc_config, load_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .model import SolveInputs, solve_horizon
from .run_paper_experiments import _arm_rows, _cfg, _summary_gate, _write_summary
from .runner import write_json
from .scenario import build_scenario

PACKAGE = "v70_lcc_v4"
ROOT = Path(__file__).resolve().parents[1]
FINAL_ROOT = ROOT / "results" / "paper_final"
OUT_ROOT = ROOT / "results" / "paper_5dc"
CFG5DC_BASE = ROOT / "v70_lcc_v4" / "configs" / "base_5dc.json"
CFG5DC_STRESS = ROOT / "v70_lcc_v4" / "configs" / "stress_5dc.json"

MODES_ALL = ["M0_benchmark", "M1_fixed_task", "M2_no_carbon", "M3_no_ac_fb",
             "M4_linked"]
EXP2_MODES = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
EXP3_MODES = ["M1_fixed_task", "M2_no_carbon", "M4_linked", "M5_risk_aware"]

#: expected row counts of the independent matrix (used by the completeness log)
EXPECTED = {
    "exp1_5dc/base": 5,
    "exp1_5dc/stress": 3,
    "exp2_5dc_sensitivity": 35 * len(EXP2_MODES),
    "exp3_5dc_risk_50d": len(DATE_LIST) * len(EXP3_MODES),
    "exp4_ieee39/base": 3,
    "exp4_ieee39/stress": 3,
}

COPY_SOURCES = {
    "exp1_5dc/base": FINAL_ROOT / "exp5_ieee14_5dc" / "base",
    "exp1_5dc/stress": FINAL_ROOT / "exp5_ieee14_5dc" / "stress",
    "exp4_ieee39/base": FINAL_ROOT / "exp4_ieee39" / "base",
    "exp4_ieee39/stress": FINAL_ROOT / "exp4_ieee39" / "stress",
}


def _sha256(path):
    path = Path(path)
    if not path.exists():
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _log(lines, text):
    stamp = time.strftime("%H:%M:%S")
    line = "%s | %s" % (stamp, text)
    print(line)
    lines.append(line)


# --------------------------------------------------------------------------- #
# exp1 / exp4: copy already-verified study directories
# --------------------------------------------------------------------------- #
def copy_study(tag, resume=True):
    """Copy one verified study directory from ``paper_final`` into ``paper_5dc``."""
    src = COPY_SOURCES[tag]
    dst = OUT_ROOT / tag
    if not src.exists():
        raise SystemExit("missing frozen source study: %s" % src)
    source_hash = _sha256(src / "summary.csv")
    if dst.exists() and resume and _sha256(dst / "summary.csv") == source_hash:
        action = "kept-existing-copy"
    else:
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
        action = "copied" if not (dst / "summary.csv").exists() else "copied"
    provenance = {
        "tag": tag,
        "source": str(src),
        "destination": str(dst),
        "source_summary_sha256": source_hash,
        "source_acceptance_passed": None,
        "copied_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "note": ("copied verbatim from the frozen 3-DC / 5-DC delivery; the study "
                 "was NOT re-solved. acceptance.py is re-run on the copy to prove "
                 "the evidence still re-derives in its new location."),
    }
    acc = src / "acceptance_checks.json"
    if acc.exists():
        try:
            provenance["source_acceptance_passed"] = bool(
                json.loads(acc.read_text(encoding="utf-8")).get("passed"))
        except ValueError:  # pragma: no cover - corrupted file
            provenance["source_acceptance_passed"] = None
    write_json(dst / "PROVENANCE.json", provenance)
    report = acceptance_verify(str(dst))
    write_json(dst / "acceptance_checks.json", report)
    return {"tag": tag, "output_dir": str(dst), "ok": bool(report["passed"]),
            "errors": report["errors"], "warnings": report["warnings"],
            "action": action, "source": str(src)}


def run_exp1_5dc(resume=True):
    return _run_copies(("exp1_5dc/base", "exp1_5dc/stress"), OUT_ROOT / "exp1_5dc",
                       resume)


def run_exp4_5dc(resume=True):
    return _run_copies(("exp4_ieee39/base", "exp4_ieee39/stress"),
                       OUT_ROOT / "exp4_ieee39", resume)


def _run_copies(tags, base_out, resume):
    base_out.mkdir(parents=True, exist_ok=True)
    runs = [copy_study(tag, resume=resume) for tag in tags]
    passed = all(run["ok"] for run in runs)
    write_json(base_out / "gate.json", {"passed": passed, "runs": runs})
    _write_root_usage(base_out, tags)
    return {"passed": passed, "runs": runs}


def _write_root_usage(base_out, tags):
    """Aggregate summary.csv / runtime_metrics.json for the copied studies."""
    rows = []
    runtimes = []
    for tag in tags:
        study = OUT_ROOT / tag
        with open(study / "summary.csv", "r", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                row["run"] = tag
                rows.append(row)
        payload = json.loads((study / "runtime_metrics.json").read_text(encoding="utf-8"))
        for entry in payload.get("table", []):
            entry["run"] = tag
            runtimes.append(entry)
    rows.sort(key=lambda r: (r["run"], r["mode"]))
    runtimes.sort(key=lambda r: (r["run"], r.get("mode") or ""))
    _write_summary(base_out, rows, runtimes)


# --------------------------------------------------------------------------- #
# exp2: four-dimensional sensitivity on the 5-DC configuration
# --------------------------------------------------------------------------- #
def exp2_points_5dc():
    """Same grid as ``exp2_sensitivity`` but derived from the 5-DC configs.

    The corridor indices, corridor ratings and renewable penetration base are
    all re-derived from ``base_5dc.json`` / ``stress_5dc.json`` instead of being
    copied, so a drifted 5-DC grid cannot silently reuse the 3-DC numbers.
    """
    cfg = _cfg(CFG5DC_BASE)
    stress = _cfg(CFG5DC_STRESS)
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
    scenario = build_scenario(cfg, "exp2_5dc_pen", seed=cfg["seed"])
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


def _point_tag(index, point):
    return "%02d_%s_%s" % (index, point["sweep"],
                           point["label"].replace(" ", "").replace("%", "pct")
                           .replace(",", "_").replace("/", ""))


def _point_job_5dc(args):
    """One sensitivity point on the 5-DC configuration (3 arms)."""
    tag, cfg_path, overrides, modes, out_dir = args
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    try:
        cfg = _cfg(cfg_path, overrides)
        cfg.setdefault("solver", {})
        cfg["solver"].setdefault("threads", 1)
        scenario = build_scenario(cfg, "exp2_5dc_" + tag, seed=cfg["seed"])
        res = _arm_rows(cfg, scenario, modes, out_dir)
        payload = {"tag": tag, "output_dir": str(out_dir),
                   "runtime_s": time.time() - started}
        payload.update({k: v for k, v in res.items()
                        if k in ("ok", "error")})
        write_json(out_dir / "point_runtime.json",
                   {"tag": tag, "runtime_s": payload["runtime_s"],
                    "ok": bool(res.get("ok"))})
        return payload
    except Exception as exc:  # pragma: no cover - surfaced in the gate
        write_json(out_dir / "point_runtime.json",
                   {"tag": tag, "runtime_s": time.time() - started, "ok": False})
        return {"tag": tag, "output_dir": str(out_dir), "ok": False,
                "error": "%s: %s" % (type(exc).__name__, exc),
                "traceback": traceback.format_exc(),
                "runtime_s": time.time() - started}


def _day_job_5dc(args):
    """One ERA5 day on the 5-DC configuration (M1/M2/M4/M5)."""
    tag, date, overrides, modes, out_dir, mip_gap = args
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    try:
        cfg = _cfg(CFG5DC_BASE, overrides)
        cfg.setdefault("solver", {})
        cfg["solver"]["mip_gap"] = float(mip_gap)
        cfg["solver"].setdefault("threads", 1)
        scenario = build_era5_scenario(cfg, date, forecast_error=True)
        write_json(out_dir / "scenario_metadata.json", scenario.metadata)
        res = _arm_rows(cfg, scenario, modes, out_dir)
        payload = {"tag": tag, "date": date, "output_dir": str(out_dir),
                   "runtime_s": time.time() - started}
        payload.update({k: v for k, v in res.items() if k in ("ok", "error")})
        write_json(out_dir / "day_runtime.json",
                   {"tag": tag, "date": date, "runtime_s": payload["runtime_s"],
                    "ok": bool(res.get("ok"))})
        return payload
    except Exception as exc:  # pragma: no cover - surfaced in the gate
        write_json(out_dir / "day_runtime.json",
                   {"tag": tag, "runtime_s": time.time() - started, "ok": False})
        return {"tag": tag, "date": date, "output_dir": str(out_dir), "ok": False,
                "error": "%s: %s" % (type(exc).__name__, exc),
                "traceback": traceback.format_exc(),
                "runtime_s": time.time() - started}


def _is_complete(path, modes):
    return all((Path(path) / mode / "metrics.json").exists() for mode in modes)


def _read_arm_rows(path, modes, key, value):
    """Rebuild summary rows for one point/day from the persisted arm evidence."""
    runtime_file = Path(path) / ("point_runtime.json" if key == "point"
                                 else "day_runtime.json")
    runtime_s = float("nan")
    if runtime_file.exists():
        runtime_s = float(json.loads(runtime_file.read_text(encoding="utf-8"))
                          .get("runtime_s") or float("nan"))
    rows = []
    runtimes = []
    for mode in modes:
        arm = Path(path) / mode
        if not (arm / "metrics.json").exists():
            continue
        metrics = json.loads((arm / "metrics.json").read_text(encoding="utf-8"))
        row = dict(metrics)
        row["mode"] = mode
        row[key] = value
        row["runtime_s"] = runtime_s
        rows.append(row)
        rt_path = arm / "runtime_metrics.json"
        rt = json.loads(rt_path.read_text(encoding="utf-8")) if rt_path.exists() else {}
        rt = dict(rt)
        rt["mode"] = mode
        rt[key] = value
        runtimes.append(rt)
    return rows, runtimes


def _infeasibility_probes_5dc():
    """Evidence about the zero/one-hour deadline slack on the 5-DC grid."""
    cfg = _cfg(CFG5DC_BASE)
    cfg.setdefault("solver", {})["threads"] = 1
    probes = []
    for delay in (0, 1):
        probe_cfg = copy.deepcopy(cfg)
        probe_cfg["workload"]["batch_delay_range"] = [0, delay]
        scenario = build_scenario(probe_cfg, "probe_5dc_delay_%d" % delay,
                                  seed=probe_cfg["seed"])
        inp = SolveInputs(
            mode="da", horizon=list(range(scenario.slots)),
            capacity=np.repeat(np.array([s["s_max"] for s in scenario.sites],
                                        dtype=float)[:, None],
                               scenario.slots, axis=1),
            task_remaining={t.task_id: t.energy_mwh for t in scenario.tasks},
            task_earliest={t.task_id: t.arrival for t in scenario.tasks},
            use_forecast=True, time_limit=120.0, mip_gap=1e-4, threads=1)
        try:
            res = solve_horizon(probe_cfg, scenario, inp)
            feasible = bool(res.feasible)
            status = res.status
            note = ("zero/one-hour deadline slack on the 5-DC split: feasible=%s"
                    % feasible)
        except Exception as exc:  # pragma: no cover - solver level error
            feasible = False
            status = "ERROR"
            note = "%s: %s" % (type(exc).__name__, exc)
        probes.append({"max_delay_h": delay, "feasible": feasible,
                       "status": status, "note": note})
    return probes


def run_exp2_5dc(workers=8, resume=True):
    base_out = OUT_ROOT / "exp2_5dc_sensitivity"
    base_out.mkdir(parents=True, exist_ok=True)
    points = exp2_points_5dc()
    jobs = []
    expected = []
    for index, point in enumerate(points):
        tag = _point_tag(index, point)
        out_dir = base_out / "points" / tag
        expected.append((tag, out_dir))
        if resume and _is_complete(out_dir, EXP2_MODES):
            continue
        jobs.append((tag, str(CFG5DC_BASE), point["overrides"], EXP2_MODES,
                     str(out_dir)))
    print("[exp2_5dc] %d points total, %d to run, %d reused"
          % (len(points), len(jobs), len(points) - len(jobs)))
    failures = []
    if jobs:
        with ProcessPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
            futures = [pool.submit(_point_job_5dc, job) for job in jobs]
            done = 0
            for fut in as_completed(futures):
                res = fut.result()
                done += 1
                if not res.get("ok"):
                    failures.append({"tag": res.get("tag"),
                                     "error": res.get("error")})
                    print("[exp2_5dc] %-44s FAILED %s"
                          % (res.get("tag"), res.get("error")))
                if done % 10 == 0 or done == len(jobs):
                    print("[exp2_5dc] %d/%d points done" % (done, len(jobs)))
    rows = []
    runtimes = []
    missing = []
    for tag, out_dir in expected:
        if not _is_complete(out_dir, EXP2_MODES):
            missing.append(tag)
            continue
        point_rows, point_runtimes = _read_arm_rows(out_dir, EXP2_MODES, "point", tag)
        rows.extend(point_rows)
        runtimes.extend(point_runtimes)
    _write_summary(base_out, rows, runtimes, key="point")
    gate = _summary_gate(rows, key="point")
    gate["failed_points"] = failures
    gate["missing_points"] = missing
    gate["n_points_expected"] = len(points)
    gate["n_points_done"] = len({r["point"] for r in rows})
    probes = _infeasibility_probes_5dc()
    gate["infeasibility_probes"] = probes
    gate["probes_all_infeasible"] = bool(all(not p["feasible"] for p in probes))
    gate["resumed_points"] = len(points) - len(jobs)
    gate["passed"] = bool(gate["passed"] and not failures and not missing
                          and gate["n_points_done"] == gate["n_points_expected"])
    write_json(base_out / "gate.json", gate)
    return gate


def run_exp3_5dc(workers=8, resume=True, mip_gap=1e-3):
    base_out = OUT_ROOT / "exp3_5dc_risk_50d"
    base_out.mkdir(parents=True, exist_ok=True)
    jobs = []
    expected = []
    for date in DATE_LIST:
        tag = "day_" + date.replace("-", "")
        out_dir = base_out / "days" / tag
        expected.append((tag, date, out_dir))
        if resume and _is_complete(out_dir, EXP3_MODES):
            continue
        jobs.append((tag, date, {"solver": {"mip_gap": float(mip_gap)}},
                     EXP3_MODES, str(out_dir), mip_gap))
    print("[exp3_5dc] %d days total, %d to run, %d reused"
          % (len(DATE_LIST), len(jobs), len(DATE_LIST) - len(jobs)))
    failures = []
    if jobs:
        with ProcessPoolExecutor(max_workers=max(1, min(workers, len(jobs)))) as pool:
            futures = [pool.submit(_day_job_5dc, job) for job in jobs]
            done = 0
            for fut in as_completed(futures):
                res = fut.result()
                done += 1
                if not res.get("ok"):
                    failures.append({"tag": res.get("tag"),
                                     "error": res.get("error")})
                    print("[exp3_5dc] %-12s FAILED %s"
                          % (res.get("tag"), res.get("error")))
                if done % 10 == 0 or done == len(jobs):
                    print("[exp3_5dc] %d/%d days done" % (done, len(jobs)))
    rows = []
    runtimes = []
    missing = []
    for tag, date, out_dir in expected:
        if not _is_complete(out_dir, EXP3_MODES):
            missing.append(tag)
            continue
        day_rows, day_runtimes = _read_arm_rows(out_dir, EXP3_MODES, "day", date)
        rows.extend(day_rows)
        runtimes.extend(day_runtimes)
    _write_summary(base_out, rows, runtimes, key="day")
    gate = _summary_gate(rows, key="day")
    gate["failed_days"] = failures
    gate["missing_days"] = missing
    gate["n_days_expected"] = len(DATE_LIST)
    gate["n_days_done"] = len({r["day"] for r in rows})
    gate["resumed_days"] = len(DATE_LIST) - len(jobs)
    days = sorted({r["day"] for r in rows})
    gate["ac_insecure_days"] = int(sum(
        1 for day in days
        if max(int(float(r.get("ac_final_insecure_slots") or 0))
               for r in rows if r["day"] == day) > 0))
    gate["passed"] = bool(gate["passed"] and not failures and not missing
                          and gate["n_days_done"] == gate["n_days_expected"])
    write_json(base_out / "risk_stats.json", _risk_stats_5dc(rows))
    write_json(base_out / "gate.json", gate)
    return gate


def _risk_stats_5dc(rows):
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
    if values.size == 0:
        return float("nan")
    tail = values[int(math.floor(0.95 * (values.size - 1))):]
    return float(tail.mean())


# --------------------------------------------------------------------------- #
# acceptance + completeness
# --------------------------------------------------------------------------- #
def acceptance_and_completeness():
    """Re-verify every study and write the acceptance/completeness logs."""
    runs = []
    for tag in COPY_SOURCES:
        study = OUT_ROOT / tag
        if not (study / "summary.csv").exists():
            runs.append({"tag": tag, "output_dir": str(study), "ok": False,
                         "errors": ["missing study directory"]})
            continue
        report = acceptance_verify(str(study))
        runs.append({"tag": tag, "output_dir": str(study),
                     "ok": bool(report["passed"]), "errors": report["errors"],
                     "warnings": report["warnings"]})
    gates = {}
    for name in ("exp2_5dc_sensitivity", "exp3_5dc_risk_50d"):
        path = OUT_ROOT / name / "gate.json"
        if path.exists():
            gate = json.loads(path.read_text(encoding="utf-8"))
            gates[name] = {"passed": bool(gate.get("passed")),
                           "n_rows": gate.get("n_rows"),
                           "n_errors": len(gate.get("errors", [])),
                           "errors": gate.get("errors", [])[:5]}
        else:
            gates[name] = {"passed": False, "errors": ["missing gate.json"]}
    checks = _completeness_rows()
    nan_free = all(row["nan_cells"] == 0 for row in checks)
    summary = {
        "package_version": PACKAGE,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "acceptance": runs,
        "gates": gates,
        "completeness": checks,
        "nan_free": nan_free,
        "passed": bool(all(r["ok"] for r in runs)
                       and all(g["passed"] for g in gates.values())
                       and nan_free
                       and all(row["missing_runs"] == 0 for row in checks)),
    }
    write_json(OUT_ROOT / "acceptance_summary.json", summary)
    write_json(OUT_ROOT / "completeness_check.json", {
        "generated_at": summary["generated_at"],
        "expected": EXPECTED,
        "rows": checks,
        "nan_free": nan_free,
        "passed": all(row["missing_runs"] == 0 and row["nan_cells"] == 0
                      for row in checks),
    })
    (OUT_ROOT / "acceptance_summary.md").write_text(_acceptance_md(summary),
                                                    encoding="utf-8")
    (OUT_ROOT / "completeness_check.md").write_text(_completeness_md(checks),
                                                    encoding="utf-8")
    return summary


def _completeness_rows():
    rows = []
    for tag, expected in EXPECTED.items():
        study = OUT_ROOT / tag
        summary_csv = study / "summary.csv"
        n_rows = 0
        if summary_csv.exists():
            with open(summary_csv, "r", encoding="utf-8-sig") as handle:
                n_rows = sum(1 for _ in csv.DictReader(handle))
        nan_cells = 0
        ac_insecure = 0
        for path in sorted(study.rglob("*.csv")):
            with open(path, "r", encoding="utf-8-sig") as handle:
                for row in csv.DictReader(handle):
                    for value in row.values():
                        if isinstance(value, str) and value.strip().lower() in (
                                "nan", "inf", "-inf", "infinity"):
                            nan_cells += 1
                    if "ac_final_insecure_slots" in row:
                        ac_insecure += int(float(row["ac_final_insecure_slots"] or 0))
        rows.append({
            "study": tag,
            "expected_runs": expected,
            "n_rows": n_rows,
            "missing_runs": max(0, expected - n_rows),
            "ac_insecure_sum": ac_insecure,
            "nan_cells": nan_cells,
            "exists": bool(summary_csv.exists()),
        })
    return rows


def _acceptance_md(summary):
    lines = ["# 5-DC 独立实验矩阵验收汇总", "",
             "生成时间：%s" % summary["generated_at"], "",
             "## 1. study 级 acceptance", "",
             "| study | acceptance | 来源 |", "|---|---|---|"]
    for run in summary["acceptance"]:
        lines.append("| `%s` | %s | acceptance_checks.json |"
                     % (run["tag"], "PASS" if run["ok"] else "FAIL"))
    lines += ["", "## 2. 扫描/风险门禁", "",
              "| 实验 | n_rows | 门禁 | errors |", "|---|---|---|---|"]
    for name, gate in summary["gates"].items():
        lines.append("| `%s` | %s | %s | %d |"
                     % (name, gate.get("n_rows"), "PASS" if gate["passed"] else "FAIL",
                        gate["n_errors"]))
    lines += ["", "## 3. 完整性", "",
              "| study | 期望 run | 实际行 | 缺失 | AC 越限合计 | NaN 单元 |",
              "|---|---|---|---|---|---|"]
    for row in summary["completeness"]:
        lines.append("| `%s` | %d | %d | %d | %d | %d |"
                     % (row["study"], row["expected_runs"], row["n_rows"],
                        row["missing_runs"], row["ac_insecure_sum"], row["nan_cells"]))
    lines += ["", "**总体：%s**" % ("PASS" if summary["passed"] else "FAIL"), ""]
    return "\n".join(lines)


def _completeness_md(checks):
    lines = ["# 5-DC 完整性检查", "",
             "| study | 期望 run | 实际行 | 缺失 | AC 越限合计 | NaN 单元 | 文件 |",
             "|---|---|---|---|---|---|---|"]
    for row in checks:
        lines.append("| `%s` | %d | %d | %d | %d | %d | %s |"
                     % (row["study"], row["expected_runs"], row["n_rows"],
                        row["missing_runs"], row["ac_insecure_sum"],
                        row["nan_cells"],
                        "是" if row["exists"] else "缺失"))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Independent pure 5-DC paper experiment matrix",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--experiments", "--exp", dest="experiments",
                        default="all",
                        help="comma list: exp1,exp2,exp3,exp4,finalize or 'all'")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--mip-gap", type=float, default=1e-3)
    parser.add_argument("--resume", dest="resume", action="store_true",
                        default=True, help="skip finished points/days (default)")
    parser.add_argument("--no-resume", dest="resume", action="store_false",
                        help="re-run finished points/days")
    args = parser.parse_args(argv)
    raw = str(args.experiments).strip().lower()
    if raw == "all":
        names = ["exp1", "exp2", "exp3", "exp4", "finalize"]
    else:
        names = [chunk.strip() for chunk in raw.split(",") if chunk.strip()]
    known = {"exp1", "exp2", "exp3", "exp4", "finalize"}
    unknown = [n for n in names if n not in known]
    if unknown:
        raise SystemExit("unknown experiment(s) %r; known: %s"
                         % (unknown, ", ".join(sorted(known))))
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    log_lines = []
    report = {}
    started = time.time()
    if "exp1" in names:
        _log(log_lines, "== exp1_5dc: copy verified IEEE14 5-DC base/stress ==")
        report["exp1_5dc"] = run_exp1_5dc(resume=args.resume)
        _log(log_lines, "[exp1_5dc] passed=%s" % report["exp1_5dc"]["passed"])
    if "exp2" in names:
        _log(log_lines, "== exp2_5dc_sensitivity: 35 points x M1/M3/M4 ==")
        gate = run_exp2_5dc(workers=args.workers, resume=args.resume)
        report["exp2_5dc_sensitivity"] = gate
        _log(log_lines, "[exp2_5dc] passed=%s rows=%s points=%s/%s"
             % (gate["passed"], gate.get("n_rows"), gate.get("n_points_done"),
                gate.get("n_points_expected")))
    if "exp3" in names:
        _log(log_lines, "== exp3_5dc_risk_50d: 50 ERA5 days x M1/M2/M4/M5 ==")
        gate = run_exp3_5dc(workers=args.workers, resume=args.resume,
                            mip_gap=args.mip_gap)
        report["exp3_5dc_risk_50d"] = gate
        _log(log_lines, "[exp3_5dc] passed=%s rows=%s days=%s/%s ac_days=%s"
             % (gate["passed"], gate.get("n_rows"), gate.get("n_days_done"),
                gate.get("n_days_expected"), gate.get("ac_insecure_days")))
    if "exp4" in names:
        _log(log_lines, "== exp4_ieee39: copy verified IEEE39 6-DC base/stress ==")
        report["exp4_ieee39"] = run_exp4_5dc(resume=args.resume)
        _log(log_lines, "[exp4] passed=%s" % report["exp4_ieee39"]["passed"])
    if "finalize" in names:
        _log(log_lines, "== acceptance + completeness ==")
        summary = acceptance_and_completeness()
        report["acceptance"] = {"passed": summary["passed"]}
        _log(log_lines, "[finalize] passed=%s" % summary["passed"])
    elapsed = time.time() - started
    log_dir = OUT_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / ("run_%s.log" % time.strftime("%Y%m%d_%H%M%S"))
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    status = {"experiments": names, "elapsed_s": round(elapsed, 1),
              "passed": all(bool(v.get("passed")) for v in report.values()),
              "log": str(log_path)}
    write_json(OUT_ROOT / "last_run.json", status)
    print(json.dumps(status, ensure_ascii=False))
    return 0 if status["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
