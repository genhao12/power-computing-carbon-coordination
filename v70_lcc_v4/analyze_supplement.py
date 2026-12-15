# -*- coding: utf-8 -*-
"""Summarise and pair the 141-cell V3 supplement results (read only)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "controlled_5dc_v3_supplement"
EXACT_VALIDATION = ROOT / "results" / "_supp_test_exact"
PAIR_KEYS = ("experiment", "case", "treatment")


def load_rows():
    rows = []
    for p in sorted(OUT.glob("*/*/*/result.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        r["path"] = str(p.relative_to(OUT))
        sc = r.get("solver_status_counts") or {}
        r["solver_status_counts"] = json.dumps(sc, sort_keys=True)
        r["solver_total_solves"] = sum(sc.values())
        rows.append(r)
    return pd.DataFrame(rows)


def slim(df):
    cols = [
        "experiment", "case", "treatment", "block", "kind", "scale", "corridor",
        "penetration", "line19", "line14", "delay_slots", "weather_date",
        "status", "eligible", "candidate_eligible", "reason",
        "curtailment_mwh", "curtail_candidate_mwh", "curtail_feedback_mwh",
        "emissions_t", "dc_carbon_responsibility_t", "dc_energy_mwh",
        "dc_green_energy_mwh", "dc_green_matching_rate", "total_cost_cny",
        "generation_cost_cny", "batch_executed_mwh", "batch_planned_mwh",
        "batch_completion_rate", "tasks_on_time", "tasks_total",
        "interactive_shed_mwh", "p95_start_wait_h", "migration_jobs",
        "strict_site_mwh", "strict_renewable_mwh", "ac_feasible", "sla_status",
        "failure_fallback_slots", "time_limit_solves", "time_limit_no_solution",
        "solver_total_solves", "solver_status_counts", "runtime_s", "path",
    ]
    cols = [c for c in cols if c in df.columns]
    return df[cols].copy()


def pair_cases(df, base_exp, left, right, out_name, base_selector=None):
    """Pair two treatments for each case in a base experiment."""
    rows = []
    d = df[df["experiment"] == base_exp].copy()
    if base_selector is not None:
        d = d[d.apply(base_selector, axis=1)]
    for case, g in d.groupby("case"):
        arms = {r["treatment"]: r for _, r in g.iterrows()}
        if left not in arms or right not in arms:
            continue
        a, b = arms[left], arms[right]
        ok = bool(a.get("eligible")) and bool(b.get("eligible"))
        item = {
            "experiment": base_exp, "case": case, "block": a.get("block"),
            "left": left, "right": right, "paired": ok,
            "left_eligible": bool(a.get("eligible")),
            "right_eligible": bool(b.get("eligible")),
            "left_status": a.get("status"), "right_status": b.get("status"),
            "left_reason": a.get("reason"), "right_reason": b.get("reason"),
        }
        for k in ("curtailment_mwh", "curtail_candidate_mwh", "curtail_feedback_mwh",
                  "emissions_t", "dc_carbon_responsibility_t", "total_cost_cny",
                  "p95_start_wait_h", "migration_jobs", "dc_energy_mwh",
                  "batch_executed_mwh"):
            av, bv = a.get(k), b.get(k)
            item["left_" + k] = av
            item["right_" + k] = bv
            if ok and av is not None and bv is not None:
                try:
                    item["delta_" + k] = float(bv) - float(av)
                except (TypeError, ValueError):
                    item["delta_" + k] = None
            else:
                item["delta_" + k] = None
        rows.append(item)
    out = pd.DataFrame(rows)
    if len(out):
        out.to_csv(OUT / out_name, index=False, encoding="utf-8-sig")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-write-md", action="store_true")
    args = ap.parse_args()
    if not OUT.exists():
        raise SystemExit("missing results directory: %s" % OUT)
    raw = load_rows()
    df = slim(raw)
    df.to_csv(OUT / "summary.csv", index=False, encoding="utf-8-sig")
    status = (df.groupby(["experiment", "status", "eligible"])
              .size().reset_index(name="n"))
    status.to_csv(OUT / "status_counts.csv", index=False, encoding="utf-8-sig")

    # E1a: S4 - S0 public scale x corridor
    e1a = pair_cases(df, "E1a", "S0", "S4", "pairs_E1a.csv")
    # E1b: S4 (from E1a) - S3 (from E1b) on identical public cases
    rows = []
    d1 = df[df["experiment"] == "E1a"]
    d3 = df[df["experiment"] == "E1b"]
    for case, g in d3.groupby("case"):
        s3 = g[g["treatment"] == "S3"]
        s4 = d1[(d1["case"] == case) & (d1["treatment"] == "S4")]
        s0 = d1[(d1["case"] == case) & (d1["treatment"] == "S0")]
        if s3.empty or s4.empty or s0.empty:
            continue
        s3, s4, s0 = s3.iloc[0], s4.iloc[0], s0.iloc[0]
        item = dict(case=case, block=s3.get("block"), eligible_s0=bool(s0.get("eligible")),
                    eligible_s3=bool(s3.get("eligible")), eligible_s4=bool(s4.get("eligible")),
                    reason_s3=s3.get("reason"), reason_s4=s4.get("reason"))
        for k in ("curtailment_mwh", "emissions_t", "total_cost_cny",
                  "p95_start_wait_h", "migration_jobs"):
            item["s0_" + k] = s0.get(k)
            item["s3_" + k] = s3.get(k)
            item["s4_" + k] = s4.get(k)
            item["s3_minus_s0_" + k] = (float(s3[k]) - float(s0[k])
                                        if s3.get("eligible") and s0.get("eligible") else None)
            item["s4_minus_s3_" + k] = (float(s4[k]) - float(s3[k])
                                        if s4.get("eligible") and s3.get("eligible") else None)
        rows.append(item)
    pd.DataFrame(rows).to_csv(OUT / "pairs_E1b.csv", index=False, encoding="utf-8-sig")

    pair_cases(df, "E2a", "S0", "S4", "pairs_E2a.csv")
    pair_cases(df, "E2b", "S0", "S4", "pairs_E2b.csv")

    # E2c: ablations relative to E2a S0/S4 at identical block/line19
    e2a = df[df["experiment"] == "E2a"]
    e2c = df[df["experiment"] == "E2c"]
    rows = []
    for (case,), g in e2c.groupby(["case"]):
        ref0 = e2a[(e2a["case"] == case) & (e2a["treatment"] == "S0")]
        ref4 = e2a[(e2a["case"] == case) & (e2a["treatment"] == "S4")]
        if ref0.empty or ref4.empty:
            continue
        r0, r4 = ref0.iloc[0], ref4.iloc[0]
        for _, row in g.iterrows():
            item = dict(case=case, arm=row["treatment"], block=row.get("block"),
                        eligible=bool(row.get("eligible")),
                        s0_eligible=bool(r0.get("eligible")),
                        s4_eligible=bool(r4.get("eligible")),
                        reason=row.get("reason"))
            for k in ("curtailment_mwh", "curtailment_mwh",
                      "curtail_candidate_mwh", "curtail_feedback_mwh",
                      "emissions_t", "dc_carbon_responsibility_t",
                      "total_cost_cny", "p95_start_wait_h", "migration_jobs",
                      "da_capacity_total_server_h", "batch_executed_mwh"):
                item[k] = row.get(k)
                item["minus_s0_" + k] = (float(row[k]) - float(r0[k])
                                         if row.get("eligible") and r0.get("eligible") and row.get(k) is not None and r0.get(k) is not None else None)
                item["minus_s4_" + k] = (float(row[k]) - float(r4[k])
                                         if row.get("eligible") and r4.get("eligible") and row.get(k) is not None and r4.get(k) is not None else None)
            rows.append(item)
    pd.DataFrame(rows).to_csv(OUT / "ablations_E2c.csv", index=False, encoding="utf-8-sig")

    # E3 benchmark table per case x arm
    rows = []
    e3 = df[df["experiment"] == "E3"]
    for case, g in e3.groupby("case"):
        for arm in ("S0", "S3", "S4"):
            src_exp = "E1b" if arm == "S3" else "E1a"
            src = df[(df["experiment"] == src_exp) & (df["case"] == case)
                     & (df["treatment"] == arm)]
            if not src.empty:
                rows.append(src.iloc[0].to_dict())
        rows.append(g.iloc[0].to_dict())
    pd.DataFrame(rows).to_csv(OUT / "benchmark_E3.csv", index=False, encoding="utf-8-sig")

    # E4 delayed vs E1a same-base S4
    e4 = df[df["experiment"] == "E4"]
    rows = []
    for _, row in e4.iterrows():
        base = str(row["case"]).replace("_d1", "")
        s4 = df[(df["experiment"] == "E1a") & (df["case"] == base)
                & (df["treatment"] == "S4")]
        if s4.empty:
            continue
        a = s4.iloc[0]
        ok = bool(a.get("eligible")) and bool(row.get("eligible"))
        item = dict(case=row["case"], base_case=base, block=row.get("block"),
                    scale=row.get("scale"), corridor=row.get("corridor"),
                    paired=ok, base_eligible=bool(a.get("eligible")),
                    delayed_eligible=bool(row.get("eligible")),
                    base_reason=a.get("reason"), delayed_reason=row.get("reason"))
        for k in ("curtailment_mwh", "emissions_t", "dc_carbon_responsibility_t",
                  "total_cost_cny", "p95_start_wait_h", "migration_jobs",
                  "batch_executed_mwh"):
            item["base_" + k] = a.get(k)
            item["delayed_" + k] = row.get(k)
            item["delta_" + k] = (float(row[k]) - float(a[k]) if ok and row.get(k) is not None and a.get(k) is not None else None)
        rows.append(item)
    pd.DataFrame(rows).to_csv(OUT / "service_E4.csv", index=False, encoding="utf-8-sig")

    if not args.no_write_md:
        lines = ["# V3 补充实验结果汇总", "",
                 "总方案数: %d" % len(df),
                 "状态分布: " + "; ".join("%s=%d" % (k, v) for k, v in
                                           df["status"].value_counts().items()) if len(df) else "",
                 "合格方案数: %d" % int(df["eligible"].fillna(False).astype(bool).sum()) if len(df) else "",
                 ""]
        def add_table(title, table):
            lines.extend(["## " + title, ""])
            if table is None or len(table) == 0:
                lines.append("无。")
                lines.append("")
                return
            show = table.copy()
            lines.append("| " + " | ".join(str(c) for c in show.columns) + " |")
            lines.append("|" + "|".join(["---"] * len(show.columns)) + "|")
            for _, r in show.iterrows():
                vals = []
                for v in r.tolist():
                    if isinstance(v, float):
                        vals.append("" if np.isnan(v) else ("%.4f" % v))
                    else:
                        vals.append(str(v))
                lines.append("| " + " | ".join(vals) + " |")
            lines.append("")
        add_table("E1a 公开负荷规模×走廊 S4-S0", e1a)
        add_table("E1b 排班贡献", pd.read_csv(OUT / "pairs_E1b.csv") if (OUT / "pairs_E1b.csv").exists() else None)
        add_table("E2a 支路19扫描", pd.read_csv(OUT / "pairs_E2a.csv") if (OUT / "pairs_E2a.csv").exists() else None)
        add_table("E2b 支路14×19", pd.read_csv(OUT / "pairs_E2b.csv") if (OUT / "pairs_E2b.csv").exists() else None)
        add_table("E2c 消融", pd.read_csv(OUT / "ablations_E2c.csv") if (OUT / "ablations_E2c.csv").exists() else None)
        add_table("E3 对标", pd.read_csv(OUT / "benchmark_E3.csv") if (OUT / "benchmark_E3.csv").exists() else None)
        add_table("E4 服务延迟", pd.read_csv(OUT / "service_E4.csv") if (OUT / "service_E4.csv").exists() else None)
        (OUT / "report_supplement.md").write_text("\n".join(lines), encoding="utf-8")
    print("rows", len(df), "eligible", int(df["eligible"].fillna(False).astype(bool).sum()))


if __name__ == "__main__":
    main()
