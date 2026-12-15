# -*- coding: utf-8 -*-
"""Full Alibaba GPU v2020 task-level reconstruction used by the V3 supplement.

This module implements the *task-level* energy convention of the V3 plan
(2026-12-13):

* each Terminated task contributes ``GPU_count * duration_h * card_power``;
* energy is integrated over the hourly interval intersection with a frozen
  24 h window;
* each job is represented inside a window by the energy slice that falls in
  that window, plus a simulated service window derived from its release time,
  duration and a declared 2 h delay allowance;
* each job is assigned to a fixed origin site by a deterministic hash.

The three complete-window conventions were checked against the V3 inventory:
732,691 positive-energy tasks, 715,261 jobs, total 1,372.800996 MWh, 67
complete 24 h windows (hours 7..73 times 24 h) with median 21.94194 MWh/day
and maximum 29.86846 MWh/day.

No raw data are modified. Outputs go under ``data_processed/public_v3``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW_TASK = ROOT / "data_raw" / "alibaba_gpu_v2020" / "extracted" / "pai_task_table.csv"
CATALOG = ROOT / "data_processed" / "alibaba_v2020_job_catalog.csv"
OUT_DIR = ROOT / "data_processed" / "public_v3"

TASK_COLUMNS = [
    "job_name", "task_name", "inst_num", "status", "start_time", "end_time",
    "plan_cpu", "plan_mem", "plan_gpu", "gpu_type",
]
POWER_W = {
    "T4": 205.1, "A10": 315.4, "P100": 319.8, "V100M16": 319.8,
    "V100M32": 319.8, "G2": 319.8, "G3": 426.4, "MISC": 300.0,
    "V100": 300.0, "": 300.0,
}
SITE_NAMES = ("DC-NW", "DC-N", "DC-C", "DC-S", "DC-E")
DELAY_BUFFER_H = 2
WINDOW_KS = list(range(7, 74))  # 67 complete 24 h windows agreed with V3


def site_index(job_name: str) -> int:
    return int(str(job_name)[:8], 16) % len(SITE_NAMES)


def read_full_tasks(path=RAW_TASK, chunksize=1_000_000):
    """Return positive-energy task rows with a corrected MWh column."""
    frames = []
    for chunk in pd.read_csv(path, header=None, names=TASK_COLUMNS,
                             chunksize=chunksize, low_memory=False):
        chunk = chunk[(chunk["status"] == "Terminated")
                      & chunk["start_time"].notna()
                      & chunk["end_time"].notna()
                      & (chunk["end_time"] > chunk["start_time"])]
        gpu = (pd.to_numeric(chunk["plan_gpu"], errors="coerce").fillna(0.0)
               / 100.0 * pd.to_numeric(chunk["inst_num"], errors="coerce").fillna(1.0))
        power = chunk["gpu_type"].map(POWER_W).fillna(300.0)
        energy = gpu * ((chunk["end_time"] - chunk["start_time"]) / 3600.0) * power / 1e6
        out = pd.DataFrame({
            "job_name": chunk["job_name"].astype(str),
            "start_s": chunk["start_time"].astype("float64").to_numpy(),
            "end_s": chunk["end_time"].astype("float64").to_numpy(),
            "gpu_count": gpu.to_numpy(dtype="float64"),
            "power_w": power.to_numpy(dtype="float64"),
            "energy_mwh": energy.to_numpy(dtype="float64"),
        })
        out = out[out["energy_mwh"] > 0]
        if len(out):
            frames.append(out)
    tasks = pd.concat(frames, ignore_index=True)
    return tasks


def build_task_cache(tasks_path=OUT_DIR / "tasks_v3.csv.gz",
                     jobs_path=OUT_DIR / "jobs_v3.csv.gz"):
    """Build the reusable task and job metadata caches."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tasks = read_full_tasks()
    tasks.to_csv(tasks_path, index=False, compression="gzip")

    meta = pd.read_csv(CATALOG, usecols=[
        "job_name", "duration_h", "release_s", "data_gb", "data_source", "gpu_type"])
    meta = meta.drop_duplicates("job_name")
    job_energy = tasks.groupby("job_name")["energy_mwh"].sum()
    job_gpu_h = None  # gpu_h can be recomputed from tasks when needed
    meta = meta.set_index("job_name")
    meta["energy_mwh_total"] = job_energy.reindex(meta.index).fillna(0.0)
    meta = meta.reset_index()
    release_fill = tasks.groupby("job_name")["start_s"].min()
    duration_fill = (tasks.assign(d=(tasks["end_s"] - tasks["start_s"]) / 3600.0)
                     .groupby("job_name")["d"].max())
    meta["release_s"] = meta["release_s"].fillna(
        release_fill.reindex(meta["job_name"]).set_axis(meta.index))
    meta["duration_h"] = meta["duration_h"].fillna(
        duration_fill.reindex(meta["job_name"]).set_axis(meta.index))
    meta["data_gb"] = meta["data_gb"].fillna(10.0)
    meta["data_source"] = meta["data_source"].fillna("SUBSTITUTE_10GB")
    meta.to_csv(jobs_path, index=False, compression="gzip")
    return tasks, meta


def load_caches(tasks_path=OUT_DIR / "tasks_v3.csv.gz",
                jobs_path=OUT_DIR / "jobs_v3.csv.gz"):
    if not Path(tasks_path).exists() or not Path(jobs_path).exists():
        return build_task_cache(tasks_path, jobs_path)
    tasks = pd.read_csv(tasks_path, float_precision="round_trip")
    jobs = pd.read_csv(jobs_path, float_precision="round_trip")
    return tasks, jobs


def daily_job_slices(tasks, jobs, window_k):
    """Return one job-day slice per job active in the aligned 24 h window.

    The output is the member-level table later aggregated into task groups.
    """
    ws = int(window_k) * 86400
    we = ws + 86400
    start = tasks["start_s"].to_numpy()
    end = tasks["end_s"].to_numpy()
    energy = tasks["energy_mwh"].to_numpy()
    overlap = np.clip(np.minimum(end, we) - np.maximum(start, ws), 0.0, None)
    mask = overlap > 0
    if not mask.any():
        return pd.DataFrame(columns=["window_k", "job_name", "origin_site", "arrival",
                                     "deadline", "energy_mwh", "data_gb", "members"])
    sub_job = tasks["job_name"].to_numpy()[mask]
    sub_start = start[mask]
    sub_end = end[mask]
    sub_energy = energy[mask]
    job_names, job_idx = np.unique(sub_job, return_inverse=True)
    n_jobs = len(job_names)

    # Integrate each task into 24 aligned hours.  Iterating over the 24 hours
    # (not over tasks) keeps the exact hourly overlap vectorised.
    hours = np.zeros((n_jobs, 24), dtype="float64")
    duration = np.maximum(sub_end - sub_start, 1e-12)
    for h in range(24):
        hl = ws + h * 3600.0
        hh = hl + 3600.0
        overlap_h = np.clip(np.minimum(sub_end, hh) - np.maximum(sub_start, hl), 0.0, None)
        if not (overlap_h > 0).any():
            continue
        hours[:, h] = np.bincount(
            job_idx, weights=sub_energy * overlap_h / duration, minlength=n_jobs)
    by_job = pd.DataFrame(hours, index=job_names)

    job_meta = jobs.set_index("job_name").reindex(job_names)
    total_energy = by_job.sum(axis=1).to_numpy()
    active = by_job.to_numpy() > 1e-12
    first_hour = np.argmax(active, axis=1)
    last_hour = 23 - np.argmax(active[:, ::-1], axis=1)
    release = job_meta["release_s"].to_numpy()
    release_slot = np.where(release <= ws, 0,
                            np.clip(np.floor((release - ws) / 3600.0), 0, 23))
    release_slot = np.minimum(release_slot.astype(int), last_hour)
    duration_h = job_meta["duration_h"].fillna(1.0).to_numpy()
    duration_slots = np.clip(np.ceil(duration_h), 1, 24).astype(int)
    deadline = np.minimum(23, np.maximum(last_hour, release_slot + duration_slots + DELAY_BUFFER_H))
    data_total = job_meta["data_gb"].to_numpy(dtype=float)
    data_slice = data_total * np.minimum(1.0, total_energy / np.maximum(
        job_meta["energy_mwh_total"].to_numpy(dtype=float), 1e-15))
    out = pd.DataFrame({
        "window_k": int(window_k),
        "job_name": by_job.index.to_numpy(),
        "origin_site": [site_index(x) for x in by_job.index],
        "arrival": release_slot.astype(int),
        "deadline": deadline.astype(int),
        "energy_mwh": total_energy,
        "data_gb": data_slice,
        "duration_h": duration_h,
        "data_source": job_meta["data_source"].to_numpy(),
        "gpu_type": job_meta["gpu_type"].to_numpy(),
    })
    return out


def build_window_jobs(tasks, jobs, out_csv=OUT_DIR / "window_jobs_v3.csv.gz"):
    frames = [daily_job_slices(tasks, jobs, k) for k in WINDOW_KS]
    table = pd.concat(frames, ignore_index=True)
    table.to_csv(out_csv, index=False, compression="gzip")
    summary = (table.groupby("window_k")
               .agg(energy_mwh=("energy_mwh", "sum"),
                    jobs=("job_name", "size"),
                    data_gb=("data_gb", "sum"),
                    sensor_jobs=("data_source", lambda s: int((s == "sensor_read_write").sum())))
               .reset_index())
    summary.to_csv(OUT_DIR / "windows_v3.csv", index=False)
    return table, summary


def aggregate_window_jobs(window_jobs, window_ks, task_prefix):
    """Combine independent window slices into one aggregated task set.

    Jobs with the same (origin site, arrival, simulated deadline, migratable)
    are aggregated.  Their exact original job-day members are retained in the
    returned member table so the lower-layer restoration can be verified.
    """
    sub = window_jobs[window_jobs["window_k"].isin(list(window_ks))].copy()
    sub["migratable"] = True
    keys = ["origin_site", "arrival", "deadline", "migratable"]
    grouped = (sub.groupby(keys, sort=True)
               .agg(energy_mwh=("energy_mwh", "sum"),
                    data_gb=("data_gb", "sum"),
                    n_jobs=("job_name", "size"),
                    n_windows=("window_k", "nunique"))
               .reset_index())
    grouped = grouped.sort_values(keys).reset_index(drop=True)
    grouped.insert(0, "task_id", ["%s-G%04d" % (task_prefix, i + 1)
                                  for i in range(len(grouped))])
    members = sub.merge(grouped[keys + ["task_id"]], on=keys, how="left", sort=False)
    members = members[["task_id", "window_k", "job_name", "origin_site", "arrival",
                       "deadline", "energy_mwh", "data_gb", "duration_h", "gpu_type",
                       "data_source"]].copy()
    tasks_out = grouped.rename(columns={"origin_site": "origin_site"}).copy()
    tasks_out["migratable"] = True
    return tasks_out, members


def aggregate_bucketed(window_jobs, window_ks, task_prefix, deadline_width):
    """Aggregate by site/arrival/deadline bucket with a conservative deadline.

    All member jobs of a group share the exact arrival slot.  The group gets
    the *minimum* simulated deadline inside the bucket, so every member job
    can be served inside the group window without relaxing its deadline.
    """
    sub = window_jobs[window_jobs["window_k"].isin(list(window_ks))].copy()
    sub["migratable"] = True
    sub["db"] = (sub["deadline"] // int(deadline_width)).astype(int)
    keys = ["origin_site", "arrival", "db", "migratable"]
    grouped = (sub.groupby(keys, sort=True)
               .agg(deadline=("deadline", "min"),
                    energy_mwh=("energy_mwh", "sum"),
                    data_gb=("data_gb", "sum"),
                    n_jobs=("job_name", "size"),
                    n_windows=("window_k", "nunique"),
                    max_deadline=("deadline", "max"))
               .reset_index())
    grouped = grouped.sort_values(keys).reset_index(drop=True)
    grouped.insert(0, "task_id", ["%s-G%04d" % (task_prefix, i + 1)
                                  for i in range(len(grouped))])
    members = sub.merge(grouped[keys + ["task_id"]], on=keys, how="left", sort=False)
    members = members[["task_id", "window_k", "job_name", "origin_site", "arrival",
                       "deadline", "energy_mwh", "data_gb", "duration_h", "gpu_type",
                       "data_source"]].copy()
    tasks_out = grouped[["task_id", "origin_site", "arrival", "deadline",
                         "energy_mwh", "data_gb", "n_jobs", "n_windows",
                         "max_deadline"]].copy()
    tasks_out["migratable"] = True
    return tasks_out, members


def select_blocks(windows, n_blocks=3, pool=16):
    """Deterministically freeze three chronological block pools.

    The 67 complete windows are split into three chronological regions.  In
    each region we keep the ``pool`` windows closest to the global median,
    then order them by closeness to the median so nested scales 1/4/8/16 use
    progressively larger (but comparable) window pools.
    """
    windows = windows.sort_values("window_k").reset_index(drop=True)
    median = float(windows["energy_mwh"].median())
    regions = np.array_split(windows, n_blocks)
    blocks = []
    for b, region in enumerate(regions, 1):
        region = region.assign(closeness=(region["energy_mwh"] - median).abs())
        chosen = region.sort_values(["closeness", "window_k"]).head(pool)
        chosen = chosen.sort_values(["closeness", "window_k"]).reset_index(drop=True)
        blocks.append({
            "block": "B%d" % b,
            "windows": [int(x) for x in chosen["window_k"]],
            "window_energies_mwh": [float(x) for x in chosen["energy_mwh"]],
            "median_window_mwh": median,
        })
    return blocks


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rebuild-cache", action="store_true")
    ap.add_argument("--skip-window-table", action="store_true")
    args = ap.parse_args(argv)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.rebuild_cache or not (OUT_DIR / "tasks_v3.csv.gz").exists():
        tasks, jobs = build_task_cache()
    else:
        tasks, jobs = load_caches()
    print("tasks", len(tasks), "jobs", len(jobs),
          "task_energy_mwh", float(tasks["energy_mwh"].sum()),
          "job_energy_mwh", float(jobs["energy_mwh_total"].sum()))
    if args.skip_window_table and (OUT_DIR / "window_jobs_v3.csv.gz").exists():
        window_jobs = pd.read_csv(OUT_DIR / "window_jobs_v3.csv.gz", float_precision="round_trip")
        summary = pd.read_csv(OUT_DIR / "windows_v3.csv")
    else:
        window_jobs, summary = build_window_jobs(tasks, jobs)
    print("windows", len(summary), "median_mwh", float(summary["energy_mwh"].median()),
          "min", float(summary["energy_mwh"].min()), "max", float(summary["energy_mwh"].max()))
    blocks = select_blocks(summary)
    for block in blocks:
        block["weather_date"] = {1: "2023-01-10", 2: "2023-05-03", 3: "2023-09-18"}[
            int(block["block"][1:])]
        block["seed"] = {1: 20261221, 2: 20261222, 3: 20261223}[int(block["block"][1:])]
        block["scale_windows"] = {
            "1": block["windows"][:1],
            "4": block["windows"][:4],
            "8": block["windows"][:8],
            "16": block["windows"][:16],
        }
    config = {
        "schema": "public_v3_blocks_1.0",
        "source": "Alibaba cluster-trace-gpu-v2020 pai_task_table (task-level integration)",
        "window_ks": WINDOW_KS,
        "median_window_mwh": float(summary["energy_mwh"].median()),
        "blocks": blocks,
        "sha256": {
            "tasks_v3.csv.gz": hashlib.sha256((OUT_DIR / "tasks_v3.csv.gz").read_bytes()).hexdigest(),
            "jobs_v3.csv.gz": hashlib.sha256((OUT_DIR / "jobs_v3.csv.gz").read_bytes()).hexdigest(),
            "window_jobs_v3.csv.gz": hashlib.sha256(
                (OUT_DIR / "window_jobs_v3.csv.gz").read_bytes()).hexdigest(),
            "windows_v3.csv": hashlib.sha256((OUT_DIR / "windows_v3.csv").read_bytes()).hexdigest(),
        },
    }
    (OUT_DIR / "blocks_v3.json").write_text(json.dumps(config, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    print("blocks written:", OUT_DIR / "blocks_v3.json")
    for block in blocks:
        for scale, wins in block["scale_windows"].items():
            tasks_out, members = aggregate_window_jobs(
                window_jobs, wins, "PB%s-S%s" % (block["block"][1:], scale))
            tasks_out.to_csv(OUT_DIR / ("%s_scale_%s_tasks.csv" % (block["block"], scale)),
                             index=False, encoding="utf-8-sig")
            members.to_csv(OUT_DIR / ("%s_scale_%s_members.csv.gz" % (block["block"], scale)),
                           index=False, compression="gzip")
            print(block["block"], scale, "windows", len(wins),
                  "energy_mwh", round(float(tasks_out["energy_mwh"].sum()), 3),
                  "groups", len(tasks_out), "member_rows", len(members))


if __name__ == "__main__":
    raise SystemExit(main())
