# -*- coding: utf-8 -*-
"""Aggregate B-batch metrics into a Liu-style cost/metric decomposition table.

Reads results/v70_lcc_v3/batch_b/<date>/<arm>/metrics.json and writes
paper/tables/table_b_decomposition.md / .csv.  No new modelling: only
aggregation of already-executed runs.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "results" / "v70_lcc_v3" / "batch_b"
OUT = ROOT / "paper" / "tables"
OUT.mkdir(exist_ok=True)

ARMS = [
    ("fixed_task_same_objective", "固定任务同目标"),
    ("linked", "完整联动"),
    ("no_line_feedback", "灵活无反馈"),
    ("no_carbon_budget", "完整联动无预算"),
]
KEYS = [
    "curtailment_mwh", "curtailment_rate", "renewable_available_mwh",
    "renewable_accepted_mwh", "emissions_t",
    "dc_carbon_responsibility_t", "dc_energy_mwh", "dc_green_energy_mwh",
    "dc_green_matching_rate",
    "generation_cost_cny", "server_cost_cny", "storage_cost_cny",
    "migration_cost_cny", "total_cost_cny",
    "batch_completion_rate", "fallback_count",
]

rows = []
for arm, label in ARMS:
    vals = {k: [] for k in KEYS}
    dates = 0
    for d in sorted(BASE.glob("2023-*")):
        p = d / arm / "metrics.json"
        if not p.exists():
            continue
        m = json.loads(p.read_text(encoding="utf-8")).get("metrics") or {}
        if not m:
            continue
        dates += 1
        for k in KEYS:
            v = m.get(k)
            if v is not None:
                vals[k].append(float(v))
    row = {"arm": arm, "label": label, "dates": dates}
    for k in KEYS:
        a = np.asarray(vals[k], dtype=float)
        row[k + "_mean"] = float(a.mean()) if a.size else float("nan")
        row[k + "_sum"] = float(a.sum()) if a.size else float("nan")
        row[k + "_median"] = float(np.median(a)) if a.size else float("nan")
    rows.append(row)

df = pd.DataFrame(rows)
# energy-weighted rates (Liu-style: total energy ratio over the 50 days)
df["curtail_rate_energy"] = 100 * df["curtailment_mwh_sum"] / df["renewable_available_mwh_sum"]
df["green_match_energy"] = 100 * df["dc_green_energy_mwh_sum"] / df["dc_energy_mwh_sum"]
df.to_csv(OUT / "table_b_decomposition.csv", index=False, encoding="utf-8-sig")

lines = []
lines.append("| 策略 | 弃电 MWh | 弃电率 % | 排放 tCO₂ | DC 碳责任 t | 绿电匹配率 % | 发电成本 元 | 服务器 元 | 储能 元 | 迁移 元 | 总成本 元 | 完成率 % | 回退/日 |")
lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for _, r in df.iterrows():
    lines.append(
        "| %s | %.2f | %.3f | %.2f | %.2f | %.2f | %.0f | %.0f | %.0f | %.0f | %.0f | %.2f | %.2f |"
        % (
            r["label"], r["curtailment_mwh_mean"], r["curtail_rate_energy"],
            r["emissions_t_mean"], r["dc_carbon_responsibility_t_mean"],
            r["green_match_energy"],
            r["generation_cost_cny_mean"], r["server_cost_cny_mean"],
            r["storage_cost_cny_mean"], r["migration_cost_cny_mean"],
            r["total_cost_cny_mean"], 100 * r["batch_completion_rate_mean"],
            r["fallback_count_mean"],
        )
    )
(OUT / "table_b_decomposition.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
print("rows:", len(df), "dirs:", df["dates"].tolist())
