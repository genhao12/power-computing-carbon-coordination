# -*- coding: utf-8 -*-
"""Alibaba cluster-trace-gpu-v2020 (PAI) → task catalog adapter.

The official v2020 release uses the seven pai_* tables; the files are headers-less
CSV inside tar.gz archives.  This module deliberately does **not** read the E:
project's ``openb_*`` files (those belong to the OpenB/v2023 format and are not
v2020).

Only the fields needed by the v70 electricity-computing-carbon model are kept:

* job release time (job table, fallback to earliest task start);
* task/instance count and GPU request (``plan_gpu`` is percent of one GPU;
  actual GPU count = plan_gpu/100 * inst_num);
* execution duration (task end - start);
* GPU·h and IT energy using the calibrated per-card power;
* data volume from the instance sensor table (read + write bytes / 1e9);
* a stratified 30-job sample over arrival segments and demand terciles.

The output is a transparent, intermediate CSV with source job IDs, not a claim
that the raw trace itself has been fully reproduced.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd

TASK_COLUMNS = [
    "job_name", "task_name", "inst_num", "status", "start_time", "end_time",
    "plan_cpu", "plan_mem", "plan_gpu", "gpu_type",
]
JOB_COLUMNS = ["job_name", "inst_id", "user", "status", "start_time", "end_time"]
SENSOR_COLUMNS = [
    "job_name", "task_name", "worker_name", "inst_id", "machine", "gpu_name",
    "cpu_usage", "gpu_wrk_util", "avg_mem", "max_mem", "avg_gpu_wrk_mem",
    "max_gpu_wrk_mem", "read", "write", "read_count", "write_count",
]
MACHINE_COLUMNS = ["machine", "gpu_type", "cap_cpu", "cap_mem", "cap_gpu"]

# calibrated per-card power (W); E: gpu_power_calibration.csv aliases
DEFAULT_GPU_POWER_W = {
    "T4": 205.1,
    "A10": 315.4,
    "P100": 319.8,
    "V100M16": 319.8,
    "V100M32": 319.8,
    "G2": 319.8,
    "G3": 426.4,
    "MISC": 300.0,
    "": 300.0,
}
DEFAULT_POWER_W = 300.0


def gpu_energy_mwh(gpu_h, gpu_power_w):
    """Card-hours times watts per card give Wh. One MWh contains 1,000,000 Wh."""
    return gpu_h * gpu_power_w / 1_000_000.0


def validate_gpu_energy(frame):
    """Validate the unscaled trace before applying any experiment multiplier."""
    required = {"task_id", "gpu_h", "gpu_power_w", "energy_mwh"}
    if frame.empty or not required.issubset(frame):
        raise ValueError("GPU energy validation requires task_id, gpu_h, gpu_power_w and energy_mwh")
    if frame.task_id.isna().any() or frame.task_id.duplicated().any():
        raise ValueError("GPU trace must have a unique ID for each job")
    if "energy_unit" in frame and not frame.energy_unit.eq("MWh").all():
        raise ValueError("Expected energy_unit MWh")
    vals = frame[["gpu_h", "gpu_power_w", "energy_mwh"]].astype(float)
    expected = gpu_energy_mwh(vals.gpu_h, vals.gpu_power_w)
    valid = (np.isfinite(vals) & (vals > 0)).all(axis=1)
    valid &= np.isclose(vals.energy_mwh, expected, rtol=1e-10, atol=0.0)
    if not valid.all():
        raise ValueError("GPU energy must equal gpu_h * gpu_power_w / 1e6 MWh, check %s"
                         % frame.loc[~valid, "task_id"].iloc[0])


def rebuild_sample(source, target):
    """Preserve the exact sample and all original data fields except the energy estimate."""
    if Path(source).resolve() == Path(target).resolve():
        raise ValueError("Keep the source trace and write to a separate output file")
    sample = pd.read_csv(source, dtype=str, keep_default_na=False)
    sample["energy_mwh"] = gpu_energy_mwh(sample.gpu_h.astype(float), sample.gpu_power_w.astype(float))
    sample["energy_unit"] = "MWh"
    validate_gpu_energy(sample)
    return write_catalog(sample, target)


def _read_csv(path, names=None, usecols=None, chunksize=500_000):
    return pd.read_csv(path, header=None, names=names, usecols=usecols,
                       chunksize=chunksize, low_memory=False)


def load_task_table(path):
    """Read and filter the task table in chunks; return one DataFrame."""
    keep = []
    for chunk in _read_csv(path, TASK_COLUMNS, usecols=[
            "job_name", "task_name", "inst_num", "status", "start_time",
            "end_time", "plan_cpu", "plan_mem", "plan_gpu", "gpu_type"]):
        chunk = chunk[(chunk["status"] == "Terminated")
                      & chunk["start_time"].notna() & chunk["end_time"].notna()]
        chunk = chunk[chunk["end_time"] > chunk["start_time"]]
        if len(chunk):
            keep.append(chunk)
    if not keep:
        return pd.DataFrame(columns=TASK_COLUMNS)
    return pd.concat(keep, ignore_index=True)


def load_jobs(path):
    if path is None or not Path(path).exists():
        return None
    frames = []
    for chunk in _read_csv(path, JOB_COLUMNS):
        frames.append(chunk)
    return pd.concat(frames, ignore_index=True) if frames else None


def load_sensor_io(path, chunksize=1_000_000):
    """Aggregate per-job read/write bytes without loading the full sensor table."""
    if path is None or not Path(path).exists():
        return None
    acc = {}
    for chunk in _read_csv(path, SENSOR_COLUMNS, usecols=["job_name", "read", "write"],
                           chunksize=chunksize):
        chunk["_bytes"] = (pd.to_numeric(chunk["read"], errors="coerce").fillna(0.0)
                           + pd.to_numeric(chunk["write"], errors="coerce").fillna(0.0))
        part = chunk.groupby("job_name", sort=False)["_bytes"].sum()
        for job, value in part.items():
            acc[job] = acc.get(job, 0.0) + float(value)
    return pd.Series(acc, name="io_bytes")


def build_job_catalog(task_path, job_path=None, sensor_path=None,
                      power_w_by_type=None):
    """Join task-level records into a job catalog with GPU·h and energy."""
    power = dict(DEFAULT_GPU_POWER_W)
    if power_w_by_type:
        power.update(power_w_by_type)
    tasks = load_task_table(task_path)
    if tasks.empty:
        raise RuntimeError("no Terminated tasks with valid duration in %s" % task_path)
    tasks["duration_h"] = (tasks["end_time"] - tasks["start_time"]) / 3600.0
    tasks["gpu_count"] = (pd.to_numeric(tasks["plan_gpu"], errors="coerce").fillna(0.0)
                          / 100.0 * pd.to_numeric(tasks["inst_num"], errors="coerce").fillna(1.0))
    tasks["gpu_h"] = tasks["gpu_count"] * tasks["duration_h"]
    g = tasks.groupby("job_name", sort=False)
    cat = pd.DataFrame({
        "task_count": g.size(),
        "inst_num": g["inst_num"].sum(),
        "duration_h": g["duration_h"].max(),
        "start_s": g["start_time"].min(),
        "end_s": g["end_time"].max(),
        "gpu_h": g["gpu_h"].sum(),
        "plan_gpu_pct_sum": g["plan_gpu"].sum(),
        "plan_cpu_pct_sum": g["plan_cpu"].sum(),
        "plan_mem_gb_sum": g["plan_mem"].sum(),
    }).reset_index()
    cat = cat[cat["gpu_h"] > 0].copy()
    cat["gpu_type"] = cat["job_name"].map(
        tasks.drop_duplicates("job_name").set_index("job_name")["gpu_type"])
    cat["gpu_type"] = cat["gpu_type"].fillna("").astype(str)
    cat["gpu_power_w"] = cat["gpu_type"].map(power).fillna(DEFAULT_POWER_W)
    cat["energy_mwh"] = gpu_energy_mwh(cat["gpu_h"], cat["gpu_power_w"])

    jobs = load_jobs(job_path)
    if jobs is not None and not jobs.empty:
        jobs = jobs.drop_duplicates("job_name").set_index("job_name")
        cat["release_s"] = cat["job_name"].map(jobs["start_time"])
    else:
        cat["release_s"] = np.nan
    cat["release_s"] = cat["release_s"].fillna(cat["start_s"])
    cat["release_s"] = cat["release_s"].astype(float)

    io = load_sensor_io(sensor_path)
    if io is not None and len(io):
        cat["io_bytes"] = cat["job_name"].map(io)
    else:
        cat["io_bytes"] = np.nan
    # fallback data volume: 10 GB per job; explicitly flagged in the output
    cat["data_gb"] = cat["io_bytes"] / 1e9
    cat["data_source"] = "sensor_read_write"
    missing = cat["data_gb"].isna() | (cat["data_gb"] <= 0)
    cat.loc[missing, "data_gb"] = 10.0
    cat.loc[missing, "data_source"] = "SUBSTITUTE_10GB"
    cat = cat.sort_values(["release_s", "job_name"]).reset_index(drop=True)
    return cat


def _first_nonempty(series):
    for value in series:
        if pd.notna(value) and str(value).strip():
            return str(value)
    return ""


def choose_window(catalog, window_h=24, min_jobs=300):
    """Pick the 24 h window with the largest number of catalog jobs."""
    if catalog.empty:
        raise RuntimeError("empty catalog")
    origin = float(catalog["release_s"].min() // 3600 * 3600)
    bins = np.floor((catalog["release_s"] - origin) / (window_h * 3600)).astype(int)
    counts = bins.value_counts()
    if counts.empty or counts.max() < min_jobs:
        raise RuntimeError("no %d h window with >= %d jobs" % (window_h, min_jobs))
    best = int(counts.idxmax())
    start = origin + best * window_h * 3600
    return start, start + window_h * 3600


def _stratified_sample(catalog, n, seed, window_start=None, segments=4, quantiles=3):
    df = catalog.copy()
    if window_start is None:
        window_start = float(df["release_s"].min())
    window_start = float(window_start)
    df["arrival_h"] = (df["release_s"] - window_start) / 3600.0
    df = df[(df["arrival_h"] >= 0) & (df["arrival_h"] < 24)].copy()
    if len(df) < n:
        raise RuntimeError("only %d jobs in window, need %d" % (len(df), n))
    df["segment"] = np.floor(df["arrival_h"] / (24.0 / segments)).astype(int).clip(0, segments - 1)
    try:
        df["demand_q"] = pd.qcut(df["gpu_h"], q=quantiles, labels=False,
                                 duplicates="drop")
    except ValueError:
        df["demand_q"] = 0
    df["demand_q"] = df["demand_q"].fillna(0).astype(int)
    rng = np.random.default_rng(int(seed))
    strata = list(df.groupby(["segment", "demand_q"], sort=True))
    total = len(df)
    alloc = {}
    remainders = []
    assigned = 0
    for key, group in strata:
        exact = n * len(group) / total
        base = int(math.floor(exact))
        alloc[key] = min(base, len(group))
        assigned += alloc[key]
        remainders.append((exact - base, key, len(group)))
    remainders.sort(reverse=True)
    for _, key, size in remainders:
        if assigned >= n:
            break
        if alloc[key] < size:
            alloc[key] += 1
            assigned += 1
    picked = []
    for key, group in strata:
        k = min(alloc.get(key, 0), len(group))
        if k:
            idx = rng.choice(group.index.to_numpy(), size=k, replace=False)
            picked.extend(idx.tolist())
    if len(picked) < n:
        pool = df.loc[~df.index.isin(picked)].index.to_numpy()
        extra = rng.choice(pool, size=min(n - len(picked), len(pool)), replace=False)
        picked.extend(extra.tolist())
    out = df.loc[picked].sort_values(["segment", "demand_q", "release_s"]).reset_index(drop=True)
    return out.head(n)


def build_24h_tasks(catalog, window_start, n=30, seed=20261207,
                    delay_h=2.0, sites=("DC-N", "DC-C", "DC-S")):
    """Select 30 jobs and map them to the model's 24 h task table."""
    sample = _stratified_sample(catalog, n=n, seed=seed, window_start=window_start)
    sample = sample.copy()
    sample["arrival_slot"] = np.floor((sample["release_s"] - window_start) / 3600.0).astype(int)
    sample["arrival_slot"] = sample["arrival_slot"].clip(0, 23)
    duration_slots = np.ceil(sample["duration_h"]).astype(int).clip(1, 24)
    sample["deadline_slot"] = np.minimum(23, sample["arrival_slot"] + duration_slots + int(round(delay_h)))
    sample["origin_site"] = [sites[i % len(sites)] for i in range(len(sample))]
    sample["task_id"] = ["ALI-V2020-%03d" % (i + 1) for i in range(len(sample))]
    sample["migratable"] = True
    sample["source"] = "Alibaba cluster-trace-gpu-v2020 (official pai_task_table)"
    cols = ["task_id", "job_name", "origin_site", "arrival_slot", "deadline_slot",
            "energy_mwh", "data_gb", "gpu_h", "duration_h", "gpu_type",
            "gpu_power_w", "data_source", "release_s", "source"]
    return sample[cols].copy()


def write_catalog(cat, out_csv):
    out = Path(out_csv)
    out.parent.mkdir(parents=True, exist_ok=True)
    cat.to_csv(out, index=False, encoding="utf-8-sig")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build 24 h task sample from Alibaba v2020 PAI tables")
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--tasks", help="pai_task_table.csv")
    source.add_argument("--rebuild-sample", help="recalculate energy from a frozen sample without resampling")
    ap.add_argument("--jobs", default=None, help="pai_job_table.csv")
    ap.add_argument("--sensor", default=None, help="pai_sensor_table.csv")
    ap.add_argument("--out", required=True, help="output 24 h workload CSV")
    ap.add_argument("--catalog", default=None, help="optional full job catalog CSV")
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--window-start", type=float, default=None,
                    help="window start in relative seconds; default = densest 24 h")
    args = ap.parse_args(argv)
    if args.rebuild_sample:
        print("Corrected GPU workload", rebuild_sample(args.rebuild_sample, args.out))
        return
    cat = build_job_catalog(args.tasks, args.jobs, args.sensor)
    if args.catalog:
        write_catalog(cat, args.catalog)
    if args.window_start is None:
        ws, we = choose_window(cat)
    else:
        ws, we = float(args.window_start), float(args.window_start) + 24 * 3600
    cat.attrs["window_start"] = ws
    tasks = build_24h_tasks(cat, ws, n=args.n, seed=args.seed)
    tasks["energy_unit"] = "MWh"
    validate_gpu_energy(tasks)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tasks.to_csv(out, index=False, encoding="utf-8-sig")
    print("catalog_jobs", len(cat), "window_start_h", round(ws / 3600, 3),
          "window_end_h", round(we / 3600, 3), "sample", len(tasks), "out", out)
    print(tasks[["task_id", "job_name", "arrival_slot", "deadline_slot",
                 "energy_mwh", "data_gb", "gpu_h"]].to_string(index=False))


if __name__ == "__main__":
    raise SystemExit(main())
