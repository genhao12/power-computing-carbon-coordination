# -*- coding: utf-8 -*-
"""Aggregation and statistics for the E1-E6 experiment batch.

Reads the per-run outputs written by :mod:`v70_lcc_v5.exp_runner` and produces

* ``results/v70_lcc_v5/analysis/*.csv`` — machine-readable tables;
* ``docs_v5/<report>.md`` — the human-readable implementation report.

The statistics used by the main experiment are paired by day:

* ``delta = curtailment(B) - curtailment(A)``; a negative value means group B
  raises green consumption;
* bootstrap percentile 95% CI of the mean delta (10 000 resamples, fixed seed);
* Wilcoxon signed-rank test of the paired deltas;
* count of improved / unchanged / worsened days.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

ANALYSIS_DIRNAME = "analysis"
BOOTSTRAP_N = 10000
BOOTSTRAP_SEED = 20261208


# --------------------------------------------------------------------------- #
# io helpers
# --------------------------------------------------------------------------- #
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


def _read_json(path):
    path = Path(path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return float("nan")
    return out


def _as_bool(value):
    """Normalise a JSON flag that may be stored as bool, 1/0 or 'true'."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(_num(value))


def _mean(values):
    values = [v for v in values if math.isfinite(v)]
    return float(np.mean(values)) if values else float("nan")


def _median(values):
    values = [v for v in values if math.isfinite(v)]
    return float(np.median(values)) if values else float("nan")


def _std(values):
    values = [v for v in values if math.isfinite(v)]
    return float(np.std(values, ddof=1)) if len(values) > 1 else float("nan")


def _fmt(value, digits=2):
    if value is None or not math.isfinite(_num(value)):
        return "—"
    out = _num(value)
    if abs(out) < 5e-3:
        out = 0.0
    return ("%%.%df" % digits) % out


def _fmt_pct(value, digits=2):
    if value is None or not math.isfinite(_num(value)):
        return "—"
    return ("%%.%df" % digits) % (100.0 * _num(value))


# --------------------------------------------------------------------------- #
# statistics
# --------------------------------------------------------------------------- #
def paired_stats(delta):
    """Mean/median, bootstrap CI, Wilcoxon p-value and win/loss counts."""
    delta = np.asarray([d for d in delta if math.isfinite(_num(d))], dtype=float)
    n = int(delta.size)
    if n == 0:
        return {"n": 0, "mean": float("nan"), "median": float("nan"),
                "ci_low": float("nan"), "ci_high": float("nan"),
                "p_value": float("nan"), "improved": 0, "unchanged": 0,
                "worsened": 0}
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    means = np.array([np.mean(rng.choice(delta, size=n, replace=True))
                      for _ in range(BOOTSTRAP_N)])
    p_value = float("nan")
    try:
        from scipy.stats import wilcoxon
        if np.any(np.abs(delta) > 1e-12):
            p_value = float(wilcoxon(delta, zero_method="wilcox").pvalue)
    except Exception:
        pass
    return {
        "n": n,
        "mean": float(np.mean(delta)),
        "median": float(np.median(delta)),
        "ci_low": float(np.percentile(means, 2.5)),
        "ci_high": float(np.percentile(means, 97.5)),
        "p_value": p_value,
        "improved": int(np.sum(delta < -1e-9)),
        "unchanged": int(np.sum(np.abs(delta) <= 1e-9)),
        "worsened": int(np.sum(delta > 1e-9)),
    }


# --------------------------------------------------------------------------- #
# E1 / E2
# --------------------------------------------------------------------------- #
def load_diagnostic(root):
    rows = []
    for tag in ("E1", "E2"):
        for day_dir in sorted(Path(root).glob("%s_*" % tag)):
            record = _read_json(day_dir / "day_summary.json")
            if not record:
                continue
            ref = record.get("reference") or {}
            rows.append({
                "experiment": tag,
                "day": record.get("day", day_dir.name.split("_", 1)[-1]),
                "group": "reference",
                "group_label": "fixed-task, no budget (E_ref)",
                "curtailment_mwh": _num(ref.get("curtailment_mwh")),
                "curtailment_candidate_mwh": float("nan"),
                "curtailment_feedback_mwh": float("nan"),
                "emissions_t": _num(ref.get("emissions_t")),
                "batch_completion_rate": float("nan"),
                "tasks_on_time_rate": float("nan"),
                "ac_feasible": "",
                "fallback_count": float("nan"),
                "carbon_cap_t": _num(ref.get("cap_t")),
                "carbon_cap_status": "not_applicable",
                "carbon_budget_overrun_t": float("nan"),
                "total_cost_cny": float("nan"),
                "failed": bool(ref.get("failed")),
                "dir": str(day_dir),
            })
            for group in ("A", "B", "C"):
                item = (record.get("groups") or {}).get(group) or {}
                if not item:
                    continue
                rows.append({
                    "experiment": tag,
                    "day": record.get("day", ""),
                    "group": group,
                    "group_label": item.get("label", group),
                    "curtailment_mwh": _num(item.get("curtailment_mwh")),
                    "curtailment_candidate_mwh": _num(item.get("curtailment_candidate_mwh")),
                    "curtailment_feedback_mwh": _num(item.get("curtailment_feedback_mwh")),
                    "emissions_t": _num(item.get("emissions_t")),
                    "batch_completion_rate": _num(item.get("batch_completion_rate")),
                    "tasks_on_time_rate": _num(item.get("tasks_on_time_rate")),
                    "ac_feasible": _as_bool(item.get("ac_feasible")),
                    "fallback_count": _num(item.get("fallback_count")),
                    "carbon_cap_t": _num(ref.get("cap_t")),
                    "carbon_cap_status": item.get("carbon_cap_status"),
                    "carbon_budget_overrun_t": _num(item.get("carbon_budget_overrun_t")),
                    "total_cost_cny": _num(item.get("total_cost_cny")),
                    "failed": bool(item.get("failed")),
                    "dir": str(day_dir),
                })
    return rows


def diagnostic_tables(rows):
    """Per-day A/B/C table and the stage decomposition table."""
    table = []
    by_day = {}
    for row in rows:
        by_day.setdefault((row["experiment"], row["day"]), {})[row["group"]] = row
    for (experiment, day), groups in sorted(by_day.items()):
        a = groups.get("A") or {}
        b = groups.get("B") or {}
        c = groups.get("C") or {}
        table.append({
            "experiment": experiment,
            "day": day,
            "A_curtail_mwh": a.get("curtailment_mwh", float("nan")),
            "B_curtail_mwh": b.get("curtailment_mwh", float("nan")),
            "C_curtail_mwh": c.get("curtailment_mwh", float("nan")),
            "B_minus_A_mwh": _num(b.get("curtailment_mwh")) - _num(a.get("curtailment_mwh")),
            "C_minus_B_mwh": _num(c.get("curtailment_mwh")) - _num(b.get("curtailment_mwh")),
            "A_emissions_t": a.get("emissions_t", float("nan")),
            "B_emissions_t": b.get("emissions_t", float("nan")),
            "C_emissions_t": c.get("emissions_t", float("nan")),
            "A_completion": a.get("batch_completion_rate", float("nan")),
            "B_completion": b.get("batch_completion_rate", float("nan")),
            "C_completion": c.get("batch_completion_rate", float("nan")),
            "A_ac_feasible": a.get("ac_feasible", ""),
            "B_ac_feasible": b.get("ac_feasible", ""),
            "C_ac_feasible": c.get("ac_feasible", ""),
        })
    stage = []
    for row in rows:
        if row["group"] == "reference":
            continue
        stage.append({
            "experiment": row["experiment"],
            "day": row["day"],
            "group": row["group"],
            "stage1_candidate_mwh": row["curtailment_candidate_mwh"],
            "stage2_after_feedback_mwh": row["curtailment_feedback_mwh"],
            "stage3_final_mwh": row["curtailment_mwh"],
            "stage1_to_stage2_mwh": (row["curtailment_feedback_mwh"]
                                     - row["curtailment_candidate_mwh"]),
            "stage2_to_stage3_mwh": (row["curtailment_mwh"]
                                     - row["curtailment_feedback_mwh"]),
        })
    return table, stage


def site_slot_attribution(root, experiment_dir, group_a, group_b):
    """Per-site and per-slot curtailment attribution between two groups."""
    path_a = Path(root) / experiment_dir / group_a / "slots.csv"
    path_b = Path(root) / experiment_dir / group_b / "slots.csv"
    if not path_a.exists() or not path_b.exists():
        return [], []
    with open(path_a, encoding="utf-8-sig") as fh:
        rows_a = {int(r["slot"]): r for r in csv.DictReader(fh)}
    with open(path_b, encoding="utf-8-sig") as fh:
        rows_b = {int(r["slot"]): r for r in csv.DictReader(fh)}
    slots = []
    for slot in sorted(set(rows_a) & set(rows_b)):
        a, b = rows_a[slot], rows_b[slot]
        delta = _num(b.get("curtail_exec_mwh")) - _num(a.get("curtail_exec_mwh"))
        slots.append({
            "slot": slot,
            "A_curtail_mwh": _num(a.get("curtail_exec_mwh")),
            "B_curtail_mwh": _num(b.get("curtail_exec_mwh")),
            "delta_mwh": delta,
            "A_batch_mwh": _num(a.get("batch_exec_mwh")),
            "B_batch_mwh": _num(b.get("batch_exec_mwh")),
            "batch_delta_mwh": _num(b.get("batch_exec_mwh")) - _num(a.get("batch_exec_mwh")),
            "A_load_mw": _num(a.get("dc_load_mw")),
            "B_load_mw": _num(b.get("dc_load_mw")),
            "load_delta_mw": _num(b.get("dc_load_mw")) - _num(a.get("dc_load_mw")),
        })
    sites = []
    aggregate = {"batch_exec_mwh", "batch_planned_slot_mwh", "batch_deficit_mwh",
                 "batch_shed_mwh", "batch_plan_da_mwh"}
    first = rows_a.get(next(iter(rows_a)), {}) if rows_a else {}
    site_columns = [k for k in first.keys()
                    if k.startswith("batch_") and k.endswith("_mwh")
                    and k not in aggregate]
    for column in site_columns:
        name = column[len("batch_"):-len("_mwh")]
        sum_a = sum(_num(rows_a[s].get(column)) for s in rows_a)
        sum_b = sum(_num(rows_b[s].get(column)) for s in rows_b)
        sites.append({
            "experiment": experiment_dir,
            "site": name,
            "A_batch_mwh": sum_a,
            "B_batch_mwh": sum_b,
            "batch_delta_mwh": sum_b - sum_a,
        })
    return slots, sites


# --------------------------------------------------------------------------- #
# E3 main experiment
# --------------------------------------------------------------------------- #
E3_GROUPS = ("A", "B", "C")


def load_e3(root):
    days = {}
    for day_dir in sorted((Path(root) / "E3_50days").iterdir()):
        if not day_dir.is_dir():
            continue
        record = _read_json(day_dir / "day_summary.json")
        if not record:
            continue
        ref = record.get("reference") or {}
        entry = {"day": record.get("day", day_dir.name), "reference": {
            "emissions_t": _num(ref.get("emissions_t")),
            "curtailment_mwh": _num(ref.get("curtailment_mwh")),
            "cap_t": _num(ref.get("cap_t")),
        }}
        for group in E3_GROUPS:
            item = (record.get("groups") or {}).get(group)
            if not item or item.get("failed"):
                entry[group] = None
                continue
            metric_path = day_dir / item.get("label", group) / "metrics.json"
            payload = _read_json(metric_path) or {}
            metrics = payload.get("metrics") or {}
            entry[group] = {
                "curtailment_mwh": _num(item.get("curtailment_mwh")),
                "curtailment_candidate_mwh": _num(item.get("curtailment_candidate_mwh")),
                "curtailment_feedback_mwh": _num(item.get("curtailment_feedback_mwh")),
                "emissions_t": _num(item.get("emissions_t")),
                "batch_completion_rate": _num(item.get("batch_completion_rate")),
                "batch_executed_mwh": _num(metrics.get("batch_executed_mwh")),
                "batch_planned_mwh": _num(metrics.get("batch_planned_mwh")),
                "tasks_on_time_rate": _num(item.get("tasks_on_time_rate")),
                "ac_feasible": _as_bool(item.get("ac_feasible")),
                "fallback_count": _num(item.get("fallback_count")),
                "carbon_cap_status": item.get("carbon_cap_status"),
                "carbon_budget_overrun_t": _num(item.get("carbon_budget_overrun_t")),
                "total_cost_cny": _num(item.get("total_cost_cny")),
                "dc_green_matching_rate": _num(metrics.get("dc_green_matching_rate")),
                "sla_met": metrics.get("sla_met"),
                "dir": str(day_dir),
            }
        days[entry["day"]] = entry
    return days


def e3_tables(days):
    main, pair_ab, pair_cb = [], [], []
    for day in sorted(days):
        entry = days[day]
        row = {"day": day, "E_ref_t": entry["reference"]["emissions_t"],
               "cap_t": entry["reference"]["cap_t"]}
        for group in E3_GROUPS:
            item = entry.get(group)
            if not item:
                row["%s_curtail_mwh" % group] = float("nan")
                continue
            row["%s_curtail_mwh" % group] = item["curtailment_mwh"]
            row["%s_emissions_t" % group] = item["emissions_t"]
            row["%s_completion" % group] = item["batch_completion_rate"]
            row["%s_ac_feasible" % group] = item["ac_feasible"]
            row["%s_carbon_status" % group] = item["carbon_cap_status"]
            row["%s_overrun_t" % group] = item["carbon_budget_overrun_t"]
            row["%s_cost_cny" % group] = item["total_cost_cny"]
        if entry.get("A") and entry.get("B"):
            pair_ab.append({
                "day": day,
                "A_curtail_mwh": entry["A"]["curtailment_mwh"],
                "B_curtail_mwh": entry["B"]["curtailment_mwh"],
                "delta_curtail_mwh": entry["B"]["curtailment_mwh"] - entry["A"]["curtailment_mwh"],
                "A_emissions_t": entry["A"]["emissions_t"],
                "B_emissions_t": entry["B"]["emissions_t"],
                "delta_emissions_t": entry["B"]["emissions_t"] - entry["A"]["emissions_t"],
                "A_completion": entry["A"]["batch_completion_rate"],
                "B_completion": entry["B"]["batch_completion_rate"],
                "A_ac_feasible": entry["A"]["ac_feasible"],
                "B_ac_feasible": entry["B"]["ac_feasible"],
            })
        if entry.get("B") and entry.get("C"):
            pair_cb.append({
                "day": day,
                "B_curtail_mwh": entry["B"]["curtailment_mwh"],
                "C_curtail_mwh": entry["C"]["curtailment_mwh"],
                "delta_curtail_mwh": entry["C"]["curtailment_mwh"] - entry["B"]["curtailment_mwh"],
                "B_emissions_t": entry["B"]["emissions_t"],
                "C_emissions_t": entry["C"]["emissions_t"],
                "delta_emissions_t": entry["C"]["emissions_t"] - entry["B"]["emissions_t"],
            })
        main.append(row)
    return main, pair_ab, pair_cb


def e3_summary(days):
    def series(group, key):
        return [days[d][group][key] for d in sorted(days)
                if days[d].get(group) and math.isfinite(_num(days[d][group].get(key)))]

    summary = {}
    for group in E3_GROUPS:
        items = [days[d][group] for d in sorted(days) if days[d].get(group)]
        summary[group] = {
            "n": len(items),
            "curtailment_mean": _mean([i["curtailment_mwh"] for i in items]),
            "curtailment_median": _median([i["curtailment_mwh"] for i in items]),
            "curtailment_std": _std([i["curtailment_mwh"] for i in items]),
            "curtailment_candidate_mean": _mean([i["curtailment_candidate_mwh"] for i in items]),
            "curtailment_feedback_mean": _mean([i["curtailment_feedback_mwh"] for i in items]),
            "emissions_mean": _mean([i["emissions_t"] for i in items]),
            "completion_mean": _mean([i["batch_completion_rate"] for i in items]),
            "batch_executed_mean": _mean([i["batch_executed_mwh"] for i in items]),
            "batch_planned_mean": _mean([i["batch_planned_mwh"] for i in items]),
            "on_time_mean": _mean([i["tasks_on_time_rate"] for i in items]),
            "ac_feasible_days": int(sum(1 for i in items if i["ac_feasible"] is True)),
            "fallback_mean": _mean([i["fallback_count"] for i in items]),
            "green_matching_mean": _mean([i["dc_green_matching_rate"] for i in items]),
            "overrun_mean": _mean([i["carbon_budget_overrun_t"] for i in items]),
            "over_days": int(sum(1 for i in items if i["carbon_cap_status"] == "over")),
            "cost_mean": _mean([i["total_cost_cny"] for i in items]),
        }
    deltas = {}
    for left, right in (("A", "B"), ("B", "C"), ("A", "C")):
        rows = [d for d in sorted(days) if days[d].get(left) and days[d].get(right)]
        values = [days[d][right]["curtailment_mwh"] - days[d][left]["curtailment_mwh"]
                  for d in rows]
        emis = [days[d][right]["emissions_t"] - days[d][left]["emissions_t"]
                for d in rows]
        stats = paired_stats(values)
        stats["emissions_mean_delta"] = _mean(emis)
        stats["pair"] = "%s_vs_%s" % (right, left)
        stats["left_mean"] = _mean([days[d][left]["curtailment_mwh"] for d in rows])
        stats["right_mean"] = _mean([days[d][right]["curtailment_mwh"] for d in rows])
        stats["left_completion"] = _mean([days[d][left]["batch_completion_rate"] for d in rows])
        stats["right_completion"] = _mean([days[d][right]["batch_completion_rate"] for d in rows])
        deltas[stats["pair"]] = stats
    return summary, deltas


# --------------------------------------------------------------------------- #
# E4 / E5 / E6
# --------------------------------------------------------------------------- #
def load_summary_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def load_e3_feedback_off(root):
    """Read the supplementary 50-day feedback-off arms (group C, feedback off)."""
    rows = []
    for path in sorted((Path(root) / "E3_50days").glob(
            "*/C_full_linkage_feedback_off/metrics.json")):
        payload = _read_json(path)
        if not payload or payload.get("failed"):
            continue
        metrics = payload.get("metrics") or {}
        rows.append({
            "day": path.parent.parent.name,
            "curtailment_mwh": _num(metrics.get("curtailment_mwh")),
            "curtailment_candidate_mwh": _num(metrics.get("curtailment_candidate_mwh")),
            "curtailment_feedback_mwh": _num(metrics.get("curtailment_feedback_mwh")),
            "emissions_t": _num(metrics.get("emissions_t")),
            "batch_completion_rate": _num(metrics.get("batch_completion_rate")),
            "tasks_on_time_rate": _num(metrics.get("tasks_on_time_rate")),
            "ac_feasible": metrics.get("ac_feasible"),
            "fallback_count": _num(metrics.get("fallback_count")),
            "carbon_cap_status": metrics.get("carbon_cap_status"),
            "cap_t": _num(payload.get("cap_t")),
        })
    return rows


def e4b_table(days, fb_rows):
    """50-day paired feedback on/off comparison (supplementary to E4)."""
    table = []
    for row in fb_rows:
        entry = days.get(row["day"]) or {}
        on = entry.get("C")
        on_curtail = on["curtailment_mwh"] if on else float("nan")
        table.append({
            "day": row["day"],
            "on_curtailment_mwh": on_curtail,
            "off_curtailment_mwh": row["curtailment_mwh"],
            "delta_mwh": row["curtailment_mwh"] - on_curtail,
            "on_emissions_t": on["emissions_t"] if on else float("nan"),
            "off_emissions_t": row["emissions_t"],
            "on_completion": on["batch_completion_rate"] if on else float("nan"),
            "off_completion": row["batch_completion_rate"],
            "on_fallback": on["fallback_count"] if on else float("nan"),
            "off_fallback": row["fallback_count"],
            "on_ac_feasible": on["ac_feasible"] if on else "",
            "off_ac_feasible": row["ac_feasible"],
        })
    return table


def stage1_corridor_check(root):
    """Check the stage-1 candidate curtailment against the bus-8 wind-corridor cap.

    ``W2`` sits on the radial bus 8 of MATPOWER case14; its only path is branch
    ``7-8``.  The day-ahead/intraday MILP therefore cannot dispatch more than the
    branch rating from that bus, and the first intraday candidate curtails
    exactly ``max(0, W2_available - rating)``.  This is group-independent, which
    is why the stage-1 column carries no A/B/C difference.
    """
    try:
        import numpy as np
        from . import abc as abc_mod
        from .config import default_config
        from .data_io.era5 import DATE_LIST, build_era5_scenario
    except Exception:
        return []
    cfg = default_config()
    rows = []
    for date in DATE_LIST:
        candidate_path = Path(root) / "E3_50days" / date / "A_fixed_task" / "metrics.json"
        payload = _read_json(candidate_path)
        if not payload:
            continue
        actual = _num((payload.get("metrics") or {}).get("curtailment_candidate_mwh"))
        try:
            scenario = abc_mod.prepare_scenario(
                build_era5_scenario(cfg, date, energy_scale=1.0))
        except Exception:
            continue
        w2 = None
        for ren in scenario.renewables:
            if ren.name == "W2":
                w2 = np.asarray(ren.available_mw, dtype=float)
        if w2 is None:
            continue
        corridor = float(np.asarray(scenario.net.rate, dtype=float)[13])
        expected = float(np.maximum(w2 - corridor, 0.0).sum())
        rows.append({"day": date, "w2_peak_mw": float(w2.max()),
                     "corridor_mva": corridor, "expected_mwh": expected,
                     "actual_mwh": actual, "diff_mwh": actual - expected})
    return rows


def e4_table(rows):
    """Pivot the feedback on/off scan into one row per capacity tier."""
    cases = {}
    for row in rows:
        case = row.get("case")
        if not case:
            continue
        entry = cases.setdefault(case, {"case": case, "base": row.get("base"),
                                        "line_scale": _num(row.get("line_scale"))})
        arm = row.get("arm")
        if arm in ("feedback_on", "feedback_off"):
            entry[arm] = row
    table = []
    for case, entry in sorted(cases.items()):
        on = entry.get("feedback_on") or {}
        off = entry.get("feedback_off") or {}
        table.append({
            "case": case,
            "base": entry.get("base"),
            "line_scale": entry.get("line_scale"),
            "on_curtailment_mwh": _num(on.get("curtailment_mwh")),
            "off_curtailment_mwh": _num(off.get("curtailment_mwh")),
            "curtailment_reduction_mwh": _num(off.get("curtailment_mwh"))
                                          - _num(on.get("curtailment_mwh")),
            "on_emissions_t": _num(on.get("emissions_t")),
            "off_emissions_t": _num(off.get("emissions_t")),
            "on_completion": _num(on.get("batch_completion_rate")),
            "off_completion": _num(off.get("batch_completion_rate")),
            "on_on_time": _num(on.get("tasks_on_time_rate")),
            "off_on_time": _num(off.get("tasks_on_time_rate")),
            "on_fallback": _num(on.get("fallback_count")),
            "off_fallback": _num(off.get("fallback_count")),
            "on_ac_feasible": on.get("ac_feasible"),
            "off_ac_feasible": off.get("ac_feasible"),
            "on_violation_slots": _num(on.get("ac_candidate_violation_slots")),
            "off_violation_slots": _num(off.get("ac_candidate_violation_slots")),
        })
    return table


def e5_table(rows):
    table = []
    for row in rows:
        table.append({
            "case": row.get("case"),
            "arm": row.get("arm"),
            "carbon_budget_enabled": row.get("carbon_budget_enabled"),
            "curtailment_mwh": _num(row.get("curtailment_mwh")),
            "curtailment_candidate_mwh": _num(row.get("curtailment_candidate_mwh")),
            "curtailment_feedback_mwh": _num(row.get("curtailment_feedback_mwh")),
            "emissions_t": _num(row.get("emissions_t")),
            "E_ref_t": _num(row.get("E_ref_t")),
            "cap_t": _num(row.get("carbon_cap_t")),
            "budget_overrun_t": _num(row.get("budget_overrun_t")),
            "carbon_cap_status": row.get("carbon_cap_status"),
            "completion": _num(row.get("batch_completion_rate")),
            "on_time": _num(row.get("tasks_on_time_rate")),
            "ac_feasible": row.get("ac_feasible"),
            "fallback_count": _num(row.get("fallback_count")),
            "total_cost_cny": _num(row.get("total_cost_cny")),
        })
    return table


def e6_table(rows):
    table = []
    for row in rows:
        table.append({
            "max_wait_h": _num(row.get("max_wait_h")),
            "failed": row.get("failed"),
            "curtailment_mwh": _num(row.get("curtailment_mwh")),
            "curtailment_candidate_mwh": _num(row.get("curtailment_candidate_mwh")),
            "curtailment_feedback_mwh": _num(row.get("curtailment_feedback_mwh")),
            "emissions_t": _num(row.get("emissions_t")),
            "completion": _num(row.get("batch_completion_rate")),
            "on_time": _num(row.get("tasks_on_time_rate")),
            "dropped_mwh": _num(row.get("batch_dropped_mwh")),
            "ac_feasible": row.get("ac_feasible"),
            "insecure_slots": _num(row.get("ac_final_insecure_slots")),
            "fallback_count": _num(row.get("fallback_count")),
            "scheduling_feasible": row.get("scheduling_feasible"),
            "carbon_cap_t": _num(row.get("carbon_cap_t")),
            "E_ref_t": _num(row.get("E_ref_t")),
            "carbon_cap_status": row.get("carbon_cap_status"),
            "total_cost_cny": _num(row.get("total_cost_cny")),
        })
    return table


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def build_all(root, docs_dir=None):
    """Read every experiment directory and write the analysis tables."""
    root = Path(root)
    out = root / ANALYSIS_DIRNAME
    out.mkdir(parents=True, exist_ok=True)
    result = {}

    diag_rows = load_diagnostic(root)
    table, stage = diagnostic_tables(diag_rows)
    _write_csv(out / "E1E2_groups.csv", table)
    _write_csv(out / "E1E2_stages.csv", stage)
    result["diagnostic"] = {"rows": diag_rows, "table": table, "stage": stage}

    for tag, experiment_dir in (("E1", "E1_2023-03-27"), ("E2", "E2_2023-12-19")):
        slots, sites = site_slot_attribution(
            root, experiment_dir, "A_fixed_task", "B_flexible_locked_schedule")
        _write_csv(out / ("%s_slot_attribution.csv" % tag), slots)
        _write_csv(out / ("%s_site_attribution.csv" % tag), sites)
        result.setdefault("attribution", {})[tag] = {"slots": slots, "sites": sites}

    days = load_e3(root)
    main, pair_ab, pair_cb = e3_tables(days)
    summary, deltas = e3_summary(days)
    _write_csv(out / "E3_daily.csv", main)
    _write_csv(out / "E3_pair_AB.csv", pair_ab)
    _write_csv(out / "E3_pair_BC.csv", pair_cb)
    _write_csv(out / "E3_summary.csv", [
        {"group": group, **values} for group, values in summary.items()])
    _write_csv(out / "E3_paired_stats.csv",
               [{**values} for values in deltas.values()])
    corridor = stage1_corridor_check(root)
    _write_csv(out / "E3_stage1_corridor.csv", corridor)
    corridor_summary = None
    if corridor:
        corridor_summary = {
            "n": len(corridor),
            "max_abs_diff_mwh": max(abs(row["diff_mwh"]) for row in corridor),
            "exact_days": sum(1 for row in corridor if abs(row["diff_mwh"]) <= 0.05),
            "corridor_mva": corridor[0]["corridor_mva"],
            "stage1_mean_mwh": _mean([row["actual_mwh"] for row in corridor]),
        }
    result["e3"] = {"days": days, "main": main, "pair_ab": pair_ab,
                    "pair_bc": pair_cb, "summary": summary, "deltas": deltas,
                    "corridor": corridor, "corridor_summary": corridor_summary}

    e4_rows = load_summary_csv(root / "E4_line_scan" / "summary.csv")
    e4 = e4_table(e4_rows)
    _write_csv(out / "E4_line_feedback.csv", e4)
    result["e4"] = {"raw": e4_rows, "table": e4}

    fb_rows = load_e3_feedback_off(root)
    e4b = e4b_table(days, fb_rows)
    _write_csv(out / "E4b_feedback_50d.csv", e4b)
    if e4b:
        deltas = [row["delta_mwh"] for row in e4b
                  if math.isfinite(_num(row["delta_mwh"]))]
        stats = paired_stats(deltas)
        stats["on_mean"] = _mean([row["on_curtailment_mwh"] for row in e4b])
        stats["off_mean"] = _mean([row["off_curtailment_mwh"] for row in e4b])
        stats["on_completion"] = _mean([row["on_completion"] for row in e4b])
        stats["off_completion"] = _mean([row["off_completion"] for row in e4b])
        stats["on_emissions"] = _mean([row["on_emissions_t"] for row in e4b])
        stats["off_emissions"] = _mean([row["off_emissions_t"] for row in e4b])
        stats["on_fallback"] = _mean([row["on_fallback"] for row in e4b])
        stats["off_fallback"] = _mean([row["off_fallback"] for row in e4b])
    else:
        stats = None
    result["e4b"] = {"raw": fb_rows, "table": e4b, "stats": stats}
    if stats:
        _write_csv(out / "E4b_feedback_stats.csv", [stats])

    e5_rows = load_summary_csv(root / "E5_carbon_budget" / "a2_interface" / "summary.csv")
    e5 = e5_table(e5_rows)
    _write_csv(out / "E5_carbon_budget.csv", e5)
    result["e5"] = {"raw": e5_rows, "table": e5}

    e6_rows = load_summary_csv(root / "E6_wait" / "a2_interface" / "summary.csv")
    e6 = e6_table(e6_rows)
    _write_csv(out / "E6_wait.csv", e6)
    result["e6"] = {"raw": e6_rows, "table": e6}
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    args = parser.parse_args()
    from .config import RESULTS_ROOT
    analysis = build_all(args.root or RESULTS_ROOT)
    print(json.dumps({
        "E1E2_rows": len(analysis["diagnostic"]["table"]),
        "E3_days": len(analysis["e3"]["days"]),
        "E3_pair_AB_days": len(analysis["e3"]["pair_ab"]),
        "E4_rows": len(analysis["e4"]["table"]),
        "E4b_days": len(analysis["e4b"]["table"]),
        "E5_rows": len(analysis["e5"]["table"]),
        "E6_rows": len(analysis["e6"]["table"]),
    }, ensure_ascii=False))
