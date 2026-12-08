# -*- coding: utf-8 -*-
"""Quantitative profile of the E: project dataset.

For each headline source table the script reports row count, column set,
time coverage and a few sanity statistics (missing share, min/max/mean).
Results are written both as JSON and as a Markdown table so the assessment
report can quote exact numbers and stay reproducible.

Usage:
    python docs/data_audit/dataset_stats.py --root "<E:\\...整合目录>" --out docs/data_audit
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np
import pandas as pd

pd.set_option("display.width", 200)


def basic(df: pd.DataFrame) -> dict:
    return {
        "rows": int(df.shape[0]),
        "cols": int(df.shape[1]),
        "columns": list(df.columns)[:40],
        "missing_share": round(float(df.isna().mean().mean()), 4),
    }


def numeric(df: pd.DataFrame, col: str) -> dict:
    if col not in df.columns:
        return {}
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    if s.empty:
        return {}
    return {
        "n": int(s.size),
        "min": round(float(s.min()), 4),
        "p50": round(float(s.median()), 4),
        "mean": round(float(s.mean()), 4),
        "max": round(float(s.max()), 4),
    }


def read_csv(path: str, **kw) -> pd.DataFrame:
    return pd.read_csv(path, **kw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    R = os.path.join
    res: dict = {}

    # ---------------------------------------------------------------- resource
    p = R(root, r"01_资源聚合与可调容量边界\算例数据\raw\openb_node_list_all_node.csv")
    df = read_csv(p)
    res["openb_node_list"] = basic(df)
    gpu_col = next((c for c in df.columns if "gpu" in c.lower() and "type" in c.lower()), None)
    if gpu_col is None:
        gpu_col = next((c for c in df.columns if "gpu" in c.lower()), None)
    if gpu_col:
        res["openb_node_list"]["gpu_model_counts"] = {
            str(k): int(v) for k, v in df[gpu_col].fillna("none").astype(str).value_counts().items()
        }

    p = R(root, r"01_资源聚合与可调容量边界\算例数据\raw\openb_pod_list_default.csv")
    df = read_csv(p)
    res["openb_pod_list"] = basic(df)
    for c in df.columns:
        if "time" in c.lower() or "start" in c.lower() or "end" in c.lower():
            s = pd.to_numeric(df[c], errors="coerce")
            if s.notna().any():
                res["openb_pod_list"][c] = {
                    "min": float(s.min()), "max": float(s.max()),
                    "hours": round(float((s.max() - s.min()) / 3600.0), 1),
                }
    if "status" in df.columns:
        res["openb_pod_list"]["status_counts"] = {
            str(k): int(v) for k, v in df["status"].astype(str).value_counts().items()
        }

    p = R(root, r"01_资源聚合与可调容量边界\算例数据\raw\mlperf_power_raw.csv")
    df = read_csv(p, low_memory=False)
    res["mlperf_power"] = basic(df)
    model_col = next((c for c in df.columns if c.lower() in ("model", "gpu_model")), None)
    pow_col = next((c for c in df.columns if "power" in c.lower()), None)
    if model_col and pow_col:
        d = df[df[pow_col].notna()]
        res["mlperf_power"]["models_with_power"] = int(d[model_col].nunique())
        res["mlperf_power"]["rows_with_power"] = int(len(d))
        res["mlperf_power"]["total_models"] = int(df[model_col].nunique())

    p = R(root, r"01_资源聚合与可调容量边界\算例数据\processed\it_load_by_node.csv")
    df = read_csv(p)
    res["it_load_by_node"] = basic(df)
    for c in df.columns:
        if "load" in c.lower() or "p_it" in c.lower() or "kw" in c.lower():
            res["it_load_by_node"].setdefault("numeric", {})[c] = numeric(df, c)

    p = R(root, r"01_资源聚合与可调容量边界\算例数据\processed\it_load_hourly.csv")
    df = read_csv(p)
    res["it_load_hourly"] = basic(df)

    p = R(root, r"01_资源聚合与可调容量边界\算例数据\processed\boundary_quantiles.csv")
    df = read_csv(p)
    res["boundary_quantiles"] = basic(df)

    p = R(root, r"01_资源聚合与可调容量边界\算例数据\processed\rolling_boundary.csv")
    df = read_csv(p)
    res["rolling_boundary"] = basic(df)

    p = R(root, r"01_资源聚合与可调容量边界\算例数据\processed\gpu_power_calibration.csv")
    df = read_csv(p)
    res["gpu_power_calibration"] = {"rows": int(len(df)), "columns": list(df.columns),
                                    "table": df.to_dict(orient="records")}

    for name in ("no_aggregation", "ups_only", "tes_only", "joint_aggregation"):
        p = R(root, rf"01_资源聚合与可调容量边界\算例数据\scenarios\{name}.csv")
        df = read_csv(p)
        res[f"scenario_{name}"] = basic(df)

    # ---------------------------------------------------------------- market
    p = R(root, r"02_市场耦合机理\data\processed\price_panel_hourly.csv")
    df = read_csv(p)
    res["price_panel_hourly"] = basic(df)
    if "timestamp" in df.columns:
        ts = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
        res["price_panel_hourly"]["time_coverage"] = [
            str(ts.min()), str(ts.max()), int(ts.notna().sum())
        ]
    for c in df.columns:
        if "lmp" in c.lower():
            res["price_panel_hourly"].setdefault("lmp", {})[c] = numeric(df, c)

    p = R(root, r"02_市场耦合机理\data\processed\carbon_shanghai_daily.csv")
    df = read_csv(p)
    res["carbon_shanghai_daily"] = basic(df)
    for c in df.columns:
        v = numeric(df, c)
        if v:
            res["carbon_shanghai_daily"].setdefault("numeric", {})[c] = v
    date_col = next((c for c in df.columns if "date" in c.lower() or "日期" in c), None)
    if date_col:
        d = pd.to_datetime(df[date_col], errors="coerce")
        res["carbon_shanghai_daily"]["date_range"] = [str(d.min().date()), str(d.max().date())]

    # ------------------------------------------------------------ clearing case
    p = R(root, r"03_电算碳协同出清\算例数据\processed\topology.json")
    topo = json.load(open(p, encoding="utf-8"))
    def topo_shape(t):
        if isinstance(t, dict):
            nodes = t.get("nodes") or t.get("hubs") or t.get("n_nodes")
            links = t.get("links") or t.get("edges") or t.get("n_links")
            return {"keys": list(t.keys())[:20],
                    "n_nodes": len(nodes) if isinstance(nodes, list) else nodes,
                    "n_links": len(links) if isinstance(links, list) else links}
        return {"type": type(t).__name__}
    res["topology_abilene"] = topo_shape(topo)
    p = R(root, r"03_电算碳协同出清\算例数据\processed\topology_geant.json")
    res["topology_geant"] = topo_shape(json.load(open(p, encoding="utf-8")))

    p = R(root, r"03_电算碳协同出清\算例数据\processed\workload_cohorts.csv")
    df = read_csv(p)
    res["workload_cohorts"] = basic(df)
    p = R(root, r"03_电算碳协同出清\算例数据\processed\workload_cohorts_geant.csv")
    res["workload_cohorts_geant"] = basic(read_csv(p))

    # ------------------------------------------------------- public data module
    std = R(root, r"07_公开数据接入与验证\03_standardized_data")
    for sub, fname in [
        ("workload", "alibaba2018_batch_task_existing_long.csv"),
        ("workload", "alibaba2018_machine_usage_existing_long.csv"),
        ("workload", "alibaba2018_machine_meta_existing_long.csv"),
        ("grid", "ieee33_case33bw_official_long.csv"),
    ]:
        p = R(std, sub, fname)
        if os.path.exists(p):
            df = read_csv(p, low_memory=False)
            res[f"std_{fname[:-9]}"] = basic(df)
    for f in ("ercot_dam_existing_2026_long.csv", "ercot_rt_existing_2026_long.csv"):
        p = R(std, "market", f)
        if os.path.exists(p):
            df = read_csv(p, low_memory=False)
            res[f"std_{f[:-9]}"] = basic(df)

    # V2.2 model inputs
    mi = R(root, r"01_资源聚合与可调容量边界\V2.2_RealData_Calibration\04_model_inputs")
    v22 = {}
    for d in sorted(os.listdir(mi)):
        full = R(mi, d)
        if not os.path.isdir(full):
            continue
        rec = {}
        for f in ("market_input.csv", "resource_input.csv", "task_input.csv", "task_catalog.csv"):
            fp = R(full, f)
            if os.path.exists(fp):
                rec[f] = int(sum(1 for _ in open(fp, encoding="utf-8"))) - 1
        v22[d] = rec
    res["v22_model_inputs"] = v22

    # ---------------------------------------------------------- emission factors
    p = R(root, r"02_市场耦合机理\data\reference\emission_factors_cn.csv")
    df = read_csv(p)
    res["emission_factors_cn"] = {
        "rows": int(len(df)),
        "years": sorted(int(y) for y in df["year"].unique()),
        "levels": {str(k): int(v) for k, v in df["level"].value_counts().items()},
        "factor_min": float(df["factor"].min()),
        "factor_max": float(df["factor"].max()),
    }

    with open(R(out, "dataset_stats.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2, default=str)

    for k, v in res.items():
        print("##", k)
        print(json.dumps(v, ensure_ascii=False, default=str)[:1200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
