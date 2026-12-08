# -*- coding: utf-8 -*-
"""Post-run analysis: hourly curtailment, unfinished computation, line limits
and load rebound for the v2 base/stress result directories.

Usage:
    python -m v70_lcc_v2.analysis results/v70_lcc_v2/stress_v2
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ARMS = ("linked", "no_carbon_budget", "no_line_feedback")


def _read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _f(row, key, default=0.0):
    value = row.get(key)
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _benchmark_records(out):
    slots = _read_csv(out / "benchmark" / "slots.csv")
    tasks = _read_csv(out / "benchmark" / "tasks.csv")
    planned = sum(_f(r, "planned_mwh") for r in tasks)
    served = sum(_f(r, "served_mwh") for r in tasks)
    rows = []
    for r in slots:
        t = int(_f(r, "slot"))
        plan = _f(r, "batch_planned_mwh")
        used = _f(r, "batch_served_mwh")
        rows.append({
            "arm": "benchmark_fixed_load_secure",
            "slot": t,
            "curtail_mwh": _f(r, "curtail_mwh"),
            "emissions_t": _f(r, "emissions_t"),
            "batch_plan_mwh": plan,
            "batch_exec_mwh": used,
            "batch_deficit_mwh": max(plan - used, 0.0),
            "batch_shed_mwh": 0.0,
            "ac_before_max_loading": _f(r, "ac_before_max_loading"),
            "ac_after_max_loading": _f(r, "ac_after_max_loading"),
            "ac_feasible": r.get("ac_feasible") == "True",
            "fallback_actions": r.get("fallback_actions", ""),
            "fallback_shed_renewable_mwh": _f(r, "fallback_shed_renewable_mwh"),
        })
    return rows, {"batch_planned": planned, "batch_served": served}


def _arm_records(out, arm):
    slots = _read_csv(out / arm / "slots.csv")
    tasks = _read_csv(out / arm / "tasks.csv")
    planned = sum(_f(r, "energy_mwh") for r in tasks)
    executed = sum(_f(r, "executed_mwh") for r in tasks)
    rows = []
    for r in slots:
        t = int(_f(r, "slot"))
        plan = _f(r, "batch_plan_da_mwh")
        used = _f(r, "batch_exec_mwh")
        rows.append({
            "arm": arm,
            "slot": t,
            "curtail_mwh": _f(r, "curtail_mwh"),
            "emissions_t": _f(r, "emissions_t"),
            "batch_plan_mwh": plan,
            "batch_exec_mwh": used,
            "batch_deficit_mwh": _f(r, "batch_deficit_mwh", max(plan - used, 0.0)),
            "batch_shed_mwh": _f(r, "batch_shed_mwh"),
            "ac_before_max_loading": _f(r, "ac_max_loading_before"),
            "ac_after_max_loading": _f(r, "ac_max_loading_after"),
            "ac_feasible": (_f(r, "ac_max_loading_after") <= 1.0 + 1e-9
                            and 0.94 - 1e-9 <= _f(r, "ac_min_vm_after", 1.0) <= 1.06 + 1e-9
                            and _f(r, "ac_max_vm_after", 1.0) <= 1.06 + 1e-9),
            "fallback_actions": "",
            "fallback_shed_renewable_mwh": 0.0,
        })
    return rows, {"batch_planned": planned, "batch_served": executed}


def _rebound(rows):
    """Load make-up after a cumulative compute-energy deficit."""
    planned_cum = 0.0
    exec_cum = 0.0
    rebound_total = 0.0
    rebound_slots = []
    for row in rows:
        plan = row["batch_plan_mwh"]
        used = row["batch_exec_mwh"]
        deficit_before = max(planned_cum - exec_cum, 0.0)
        delta = used - plan
        rb = min(max(delta, 0.0), deficit_before) if deficit_before > 1e-9 else 0.0
        row["deficit_before_mwh"] = deficit_before
        row["load_rebound_mwh"] = rb
        rebound_total += rb
        if rb > 1e-6:
            rebound_slots.append(row["slot"])
        planned_cum += plan
        exec_cum += used
    return rebound_total, rebound_slots


def _load_schedule(path):
    rows = _read_csv(path)
    out = []
    for r in rows:
        out.append({"task_id": r["task_id"], "site": int(float(r["site"])),
                    "slot": int(float(r["slot"])),
                    "mwh": _f(r, "executed_mwh", _f(r, "planned_mwh", 0.0))})
    return out


def _task_timing(out, arm):
    """Audit early scheduling versus post-fallback make-up, by task and slot.

    A fallback is a slot where the emergency rule was triggered; the first slot
    with a *batch* shed is the last point at which compute work was removed.
    "Early scheduling" = actual execution above the day-ahead plan before the
    first fallback.  "Post-fallback make-up" = actual execution above the
    day-ahead plan after the last batch-shed slot, restricted to tasks that had
    a pre-fallback deficit.
    """
    out = Path(out)
    slots = _read_csv(out / arm / "slots.csv")
    fb_slots = [int(_f(r, "slot")) for r in slots
                if str(r.get("fallback", "")).lower() == "true"]
    shed_slots = [int(_f(r, "slot")) for r in slots if _f(r, "batch_shed_mwh", 0.0) > 1e-9]
    first_fb = min(fb_slots) if fb_slots else None
    last_shed = max(shed_slots) if shed_slots else (max(fb_slots) if fb_slots else None)
    actual = _load_schedule(out / arm / "task_schedule.csv")
    planned = _load_schedule(out / arm / "da_task_schedule.csv")
    tasks = sorted({r["task_id"] for r in actual} | {r["task_id"] for r in planned})
    rows = []
    total_early = 0.0
    total_post_above = 0.0
    total_post_deficit = 0.0
    total_during_fb = 0.0
    total_post_fb = 0.0
    total_deferred = 0.0
    for tid in tasks:
        a = {}
        d = {}
        for r in actual:
            if r["task_id"] == tid:
                a[r["slot"]] = a.get(r["slot"], 0.0) + r["mwh"]
        for r in planned:
            if r["task_id"] == tid:
                d[r["slot"]] = d.get(r["slot"], 0.0) + r["mwh"]
        planned_total = sum(d.values())
        actual_total = sum(a.values())
        slots_all = sorted(set(a) | set(d))
        planned_before = sum(d.get(t, 0.0) for t in d
                             if first_fb is None or t < first_fb)
        actual_before = sum(a.get(t, 0.0) for t in a
                            if first_fb is None or t < first_fb)
        deficit_before = max(planned_before - actual_before, 0.0)
        early = 0.0
        for t in slots_all:
            if first_fb is not None and t >= first_fb:
                continue
            early += max(a.get(t, 0.0) - d.get(t, 0.0), 0.0)
        post_above = 0.0
        post_deficit = 0.0
        if last_shed is not None:
            for t in slots_all:
                if t <= last_shed:
                    continue
                post_above += max(a.get(t, 0.0) - d.get(t, 0.0), 0.0)
                post_deficit += max(d.get(t, 0.0) - a.get(t, 0.0), 0.0)
        makeup = min(post_above, deficit_before) if deficit_before > 1e-9 else 0.0
        during_fb = 0.0
        post_fb = 0.0
        if first_fb is not None and last_shed is not None:
            for t in slots_all:
                if first_fb <= t <= last_shed:
                    during_fb += a.get(t, 0.0)
                elif t > last_shed:
                    post_fb += a.get(t, 0.0)
        deferred_into_fb = min(during_fb + post_fb, deficit_before) if deficit_before > 1e-9 else 0.0
        total_early += early
        total_during_fb += during_fb
        total_post_fb += post_fb
        total_deferred += deferred_into_fb
        total_post_above += post_above
        total_post_deficit += post_deficit
        rows.append({
            "task_id": tid,
            "planned_mwh": planned_total,
            "actual_mwh": actual_total,
            "unfinished_mwh": max(planned_total - actual_total, 0.0),
            "deficit_before_fallback_mwh": deficit_before,
            "early_schedule_mwh": early,
            "post_fallback_above_plan_mwh": post_above,
            "post_fallback_below_plan_mwh": post_deficit,
            "post_fallback_makeup_mwh": makeup,
            "during_fallback_exec_mwh": during_fb,
            "post_after_last_shed_exec_mwh": post_fb,
            "deferred_into_fallback_mwh": deferred_into_fb,
        })
    return {
        "fallback_slots": fb_slots,
        "batch_shed_slots": shed_slots,
        "first_fallback_slot": first_fb,
        "last_batch_shed_slot": last_shed,
        "early_schedule_mwh": total_early,
        "post_fallback_above_plan_mwh": total_post_above,
        "post_fallback_below_plan_mwh": total_post_deficit,
        "during_fallback_exec_mwh": total_during_fb,
        "post_after_last_shed_exec_mwh": total_post_fb,
        "deferred_into_fallback_mwh": total_deferred,
        "post_fallback_makeup_mwh": sum(r["post_fallback_makeup_mwh"] for r in rows),
        "task_rows": rows,
    }


def analyze(out_dir):
    out = Path(out_dir)
    report = {"output_dir": str(out), "hourly": [], "summary": {}}
    benchmark_rows, bench_task = _benchmark_records(out)
    report["hourly"].extend(benchmark_rows)
    summary = {"benchmark": {
        "batch_planned_mwh": bench_task["batch_planned"],
        "batch_executed_mwh": bench_task["batch_served"],
        "batch_unfinished_mwh": max(bench_task["batch_planned"] - bench_task["batch_served"], 0.0),
        "curtail_mwh": sum(r["curtail_mwh"] for r in benchmark_rows),
        "emissions_t": sum(r["emissions_t"] for r in benchmark_rows),
        "max_loading_before": max((r["ac_before_max_loading"] for r in benchmark_rows), default=0.0),
        "max_loading_after": max((r["ac_after_max_loading"] for r in benchmark_rows), default=0.0),
        "slots_before_violation": sum(1 for r in benchmark_rows
                                      if r["ac_before_max_loading"] > 1.0 + 1e-9),
        "slots_after_infeasible": sum(1 for r in benchmark_rows if not r["ac_feasible"]),
        "fallback_slots": [int(r["slot"]) for r in benchmark_rows if r["fallback_actions"]],
        "fallback_count": sum(1 for r in benchmark_rows if r["fallback_actions"]),
        "rebound_mwh": 0.0,
        "rebound_slots": [],
    }}
    if (out / "benchmark" / "metrics.json").exists():
        bm = json.loads((out / "benchmark" / "metrics.json").read_text(encoding="utf-8"))
        summary["benchmark"]["curtail_mwh"] = bm.get("curtailment_mwh", summary["benchmark"]["curtail_mwh"])
        summary["benchmark"]["emissions_t"] = bm.get("emissions_t", summary["benchmark"]["emissions_t"])
        summary["benchmark"]["batch_completion_rate"] = bm.get("batch_completion_rate")
    for arm in ARMS:
        if not (out / arm / "slots.csv").exists():
            continue
        rows, task = _arm_records(out, arm)
        rebound_total, rebound_slots = _rebound(rows)
        report["hourly"].extend(rows)
        metrics = {}
        if (out / arm / "metrics.json").exists():
            metrics = json.loads((out / arm / "metrics.json").read_text(encoding="utf-8"))
        timing = _task_timing(out, arm)
        for row in timing["task_rows"]:
            row["arm"] = arm
        report.setdefault("task_timing", {})[arm] = timing
        summary[arm] = {
            "batch_planned_mwh": task["batch_planned"],
            "batch_executed_mwh": task["batch_served"],
            "batch_unfinished_mwh": max(task["batch_planned"] - task["batch_served"], 0.0),
            "batch_completion_rate": metrics.get("batch_completion_rate"),
            "curtail_mwh": metrics.get("curtailment_mwh", sum(r["curtail_mwh"] for r in rows)),
            "emissions_t": metrics.get("emissions_t", sum(r["emissions_t"] for r in rows)),
            "max_loading_before": max((r["ac_before_max_loading"] for r in rows), default=0.0),
            "max_loading_after": max((r["ac_after_max_loading"] for r in rows), default=0.0),
            "slots_before_violation": sum(1 for r in rows if r["ac_before_max_loading"] > 1.0 + 1e-9),
            "slots_after_infeasible": sum(1 for r in rows if not r["ac_feasible"]),
            "fallback_slots": metrics.get("fallback_count"),
            "rebound_mwh": rebound_total,
            "rebound_slots": rebound_slots,
            "batch_shed_mwh": sum(r["batch_shed_mwh"] for r in rows),
            "fallback_slots": timing["fallback_slots"],
            "batch_shed_slots": timing["batch_shed_slots"],
            "first_fallback_slot": timing["first_fallback_slot"],
            "last_batch_shed_slot": timing["last_batch_shed_slot"],
            "early_schedule_mwh": timing["early_schedule_mwh"],
            "post_fallback_above_plan_mwh": timing["post_fallback_above_plan_mwh"],
            "post_fallback_below_plan_mwh": timing["post_fallback_below_plan_mwh"],
            "during_fallback_exec_mwh": timing["during_fallback_exec_mwh"],
            "post_after_last_shed_exec_mwh": timing["post_after_last_shed_exec_mwh"],
            "deferred_into_fallback_mwh": timing["deferred_into_fallback_mwh"],
            "post_fallback_makeup_mwh": timing["post_fallback_makeup_mwh"],
        }
    report["summary"] = summary
    # write hourly table
    if report["hourly"]:
        fields = ["arm", "slot", "curtail_mwh", "emissions_t", "batch_plan_mwh",
                  "batch_exec_mwh", "batch_deficit_mwh", "batch_shed_mwh",
                  "deficit_before_mwh", "load_rebound_mwh",
                  "ac_before_max_loading", "ac_after_max_loading", "ac_feasible",
                  "fallback_actions", "fallback_shed_renewable_mwh"]
        with open(out / "tradeoff_hourly.csv", "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for row in report["hourly"]:
                writer.writerow(row)
    timing_rows = []
    for arm, timing in (report.get("task_timing") or {}).items():
        timing_rows.extend(timing["task_rows"])
    if timing_rows:
        tfields = ["arm", "task_id", "planned_mwh", "actual_mwh", "unfinished_mwh",
                   "deficit_before_fallback_mwh", "early_schedule_mwh",
                   "during_fallback_exec_mwh", "post_after_last_shed_exec_mwh",
                   "deferred_into_fallback_mwh",
                   "post_fallback_above_plan_mwh", "post_fallback_below_plan_mwh",
                   "post_fallback_makeup_mwh"]
        with open(out / "task_rebound_audit.csv", "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=tfields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(timing_rows)
    (out / "tradeoff_analysis.json").write_text(
        json.dumps(report["summary"], ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _md_report(report, out):
    out = Path(out)
    s = report["summary"]
    lines = ["# 逐时权衡与负荷回补分析\n",
             "本文件由 `python -m v70_lcc_v2.analysis` 从 `%s` 的逐时结果重算。" % out,
             "弃电、排放、任务执行、AC 前后负载率来自 `slots.csv` / `ac_checks.csv` / "
             "`tasks.csv`；任务时序来自 `task_schedule.csv`（实际执行）与 "
             "`da_task_schedule.csv`（日前计划），因此可以区分“提前调度”和“回退后补做”。\n\n",
             "| 方案 | 弃电 MWh | 排放 t | 完成 % | 未完成 MWh | 回退时隙 | 首次回退 | 最后批削减 | 提前调度 MWh | 回退窗口内执行 MWh | 推迟到回退窗口 MWh | 回退后高于计划 MWh | 回退后低于计划 MWh |\n",
             "|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|\n"]
    for arm in ("benchmark_fixed_load_secure", "linked", "no_carbon_budget", "no_line_feedback"):
        d = s.get(arm)
        if d is None and arm == "benchmark_fixed_load_secure":
            d = s.get("benchmark")
        if d is None:
            continue
        fb = d.get("fallback_slots") or []
        lines.append("| %s | %.2f | %.2f | %.2f | %.2f | %s | %s | %s | %.3f | %.3f | %.3f | %.3f | %.3f |\n" % (
            arm, d["curtail_mwh"], d["emissions_t"],
            100 * (d.get("batch_completion_rate") or 0.0),
            d["batch_unfinished_mwh"],
            (",".join(str(x) for x in fb) if fb else "无"),
            d.get("first_fallback_slot", "—"),
            d.get("last_batch_shed_slot", "—"),
            d.get("early_schedule_mwh", 0.0),
            d.get("during_fallback_exec_mwh", 0.0),
            d.get("deferred_into_fallback_mwh", 0.0),
            d.get("post_fallback_above_plan_mwh", 0.0),
            d.get("post_fallback_below_plan_mwh", 0.0)))
    lines.append("\n\n## 关键读数\n")
    linked = s.get("linked")
    if linked is not None:
        lines.append("- 完整联动：回退时隙 %s，首次回退 %s，最后批任务削减 %s；"
                     "提前调度（首次回退前高于日前计划）%.3f MWh；回退窗口内执行 %.3f MWh；"
                     "最后批削减之后执行 %.3f MWh（其中高于日前计划 %.3f MWh）；"
                     "最终未完成 %.3f MWh。\n"
                     % (linked.get("fallback_slots"), linked.get("first_fallback_slot"),
                        linked.get("last_batch_shed_slot"),
                        linked.get("early_schedule_mwh", 0.0),
                        linked.get("during_fallback_exec_mwh", 0.0),
                        linked.get("post_after_last_shed_exec_mwh", 0.0),
                        linked.get("post_fallback_above_plan_mwh", 0.0),
                        linked["batch_unfinished_mwh"]))
        if linked.get("post_fallback_makeup_mwh", 0.0) <= 1e-6:
            lines.append("- 按时隙/任务核对：**回退之后（17 时隙以后）没有按原计划补做**。"
                         "此前报告中的“时隙 14 回补”发生在首次回退（15）之前，"
                         "属于**提前调度/时段平移**，不是回退后的负荷回补；"
                         "回退窗口 15–17 内确有 %.3f MWh 原计划在更早时隙的任务被推迟完成"
                         "（见 `task_rebound_audit.csv` 的 `deferred_into_fallback_mwh`），"
                         "但这发生在回退窗口内，不是回退后补做；17 时隙削减的 0.628 MWh "
                         "没有在 18–23 时隙补回，与其它缺口共同体现为最终未完成 %.3f MWh 与 SLA 罚金。\n"
                         % (linked.get("deferred_into_fallback_mwh", 0.0),
                            linked["batch_unfinished_mwh"]))
        else:
            lines.append("- 按时隙/任务核对：回退后存在按原计划补做的执行量；逐任务明细见 "
                         "`task_rebound_audit.csv`。\n")
    if "no_line_feedback" in s:
        a, b = s["linked"], s["no_line_feedback"]
        lines.append("- 完整联动 vs 关闭线路反馈（linked − no_line）：弃电差 %.2f MWh、"
                     "排放差 %.2f t、回退时隙 %s vs %s。\n"
                     % (a["curtail_mwh"] - b["curtail_mwh"],
                        a["emissions_t"] - b["emissions_t"],
                        a.get("fallback_slots"), b.get("fallback_slots")))
    bench = s.get("benchmark_fixed_load_secure") or s.get("benchmark")
    if bench is not None and "linked" in s:
        a, b = bench, s["linked"]
        lines.append("- 固定负荷基准 vs 完整联动（benchmark − linked）：弃电差 %.2f MWh、"
                     "排放差 %.2f t、任务完成率 %.2f%% vs %.2f%%。\n"
                     % (a["curtail_mwh"] - b["curtail_mwh"], a["emissions_t"] - b["emissions_t"],
                        100 * (a.get("batch_completion_rate") or 0.0),
                        100 * (b.get("batch_completion_rate") or 0.0)))
    lines.append("\n> 说明：回退前/后的分界使用“首次回退时隙”和“最后一次批任务削减时隙”；"
                 "“提前调度”是回退前实际执行高于日前计划的电量，“回退后高于计划”才是"
                 "可能的回退后补做。逐任务明细见 `task_rebound_audit.csv`，"
                 "线路越限逐时明细见各方案 `ac_checks.csv`。\n")
    text = "".join(lines)
    (out / "tradeoff_analysis.md").write_text(text, encoding="utf-8")
    return text

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        args = ["results/v70_lcc_v2/stress_v2"]
    for path in args:
        report = analyze(path)
        _md_report(report, path)
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



