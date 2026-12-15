"""Small held-out study of day-ahead forecasts versus intraday perfect foresight.

Both policies know the complete job catalogue and interactive profile. Both use
forecasts for day-ahead dispatch, its AC loss estimates and its carbon signal.
At each intraday solve the rolling policy reveals the current hour only. The
other policy sees all remaining actual values starting at the first ID solve.
The immutable actual scenario is used for final AC validation and accounting.
"""
import argparse
import copy
import hashlib
import logging
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from . import runner
from .audit_controlled import audit_executed, read_csv, read_json, require
from .config import load_config
from .controlled import CONFIG, OUT, PUBLIC_TASKS, ROOT, fingerprint, fixed_reference, treatment
from .data_io import era5
from .data_io.alibaba_v2020 import (
    build_24h_tasks, choose_window, gpu_energy_mwh, validate_gpu_energy,
)
from .run_controlled import evidence, protocol_hash
from .runner import write_csv, write_json
from .scenario import _ar1_noise
from .verify_generation import verify_day

DEST = OUT / "sensitivity"
CATALOGUE = ROOT / "data_processed/alibaba_v2020_job_catalog.csv"
DATES = ("2023-01-15", "2023-07-15")
SEEDS = (111, 222)
SAMPLE_SEED = 20261213
INFORMATION = ("perfect", "rolling")


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for part in iter(lambda: fh.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def prepare_sample(dest):
    """Freeze a separate 24-hour arrival cohort and preserve its original names."""
    dest.mkdir(parents=True, exist_ok=True)
    primary = pd.read_csv(PUBLIC_TASKS)
    cols = ["job_name", "gpu_h", "gpu_power_w", "data_gb", "duration_h",
            "gpu_type", "data_source", "release_s"]
    # The old catalogue's energy column is deliberately never read.
    catalog = pd.read_csv(CATALOGUE, usecols=cols, low_memory=False)
    lo, hi = primary.release_s.min(), primary.release_s.max()
    eligible = catalog.loc[~catalog.job_name.isin(primary.job_name)
                           & ((catalog.release_s < lo - 86400)
                              | (catalog.release_s > hi + 86400))].copy()
    start, end = choose_window(eligible)
    window = eligible.loc[(eligible.release_s >= start) & (eligible.release_s < end)].copy()
    window["energy_mwh"] = gpu_energy_mwh(window.gpu_h, window.gpu_power_w)
    sample = build_24h_tasks(window, start, n=30, seed=SAMPLE_SEED)
    sample["task_id"] = ["HOLDOUT-%03d" % (i+1) for i in range(len(sample))]
    sample["energy_unit"] = "MWh"
    validate_gpu_energy(sample)
    require(sample.job_name.nunique() == 30 and
            not set(sample.job_name) & set(primary.job_name), "overlap with primary jobs")
    require(not set(DATES) & set(era5.DATE_LIST), "dates are not held out")
    file = dest / "forecast_tasks.csv"
    sample.to_csv(file, index=False, encoding="utf-8-sig")
    sources = {p.name: digest(p) for p in (CATALOGUE, PUBLIC_TASKS, file, Path(__file__),
               Path(__file__).with_name("verify_generation.py"),
               Path(__file__).with_name("ac_recovery.py"))}
    manifest = dict(
        catalogue=str(CATALOGUE.relative_to(ROOT)), source_sha256=sources,
        main_protocol=protocol_hash(), window_start_s=start, window_end_s=end,
        cohort_size=len(window), n_jobs=len(sample), shared_job_names=0, sample_seed=SAMPLE_SEED,
        sample_mwh=float(sample.energy_mwh.sum()), min_job_mwh=float(sample.energy_mwh.min()),
        substitute_data_jobs=int((sample.data_source != "sensor_read_write").sum()),
        weather_dates=DATES, error_seeds=SEEDS, information=INFORMATION, scenarios=16,
        sample_rule="Densest separate release window, 4 time strata by 3 GPU-hour quantiles.",
        information_rule=__doc__, weather_source="local archive, held-out dates from the same year",
        forecast_rule="AR(1), rho=0.6, independent streams by date and seed. "
                      "Future renewable and base load use the day-ahead forecasts. "
                      "Reactive demand uses the network Q/P ratio. No updated forecast provider.",
        limits="One held-out job cohort. Two dates and two seeds are crossed. "
               "These repeated estimates do not represent independent annual draws.",
    )
    write_json(dest / "forecast_design.json", manifest)
    return manifest


def scenario(date, seed, sample):
    require(date in DATES and date not in era5.DATE_LIST, "unknown holdout")
    cfg = load_config(str(CONFIG / "base_5dc.json"))
    cfg["solver"].update(threads=1, mip_gap=1e-3, da_time_limit=30, id_time_limit=8)
    cfg["carbon"]["carbon_price_cny_per_t"] = 150.0
    # Scope the additional archive date to this one build. Never change the
    # registered 50 dates or the main experimental design.
    with patch.object(era5, "DATE_LIST", [date]):
        sc = era5.build_era5_scenario(cfg, date, tasks_csv=sample,
                                     cache_dir=ROOT / "data_raw/era5", forecast_error=False)
    rng = np.random.default_rng([int(date.replace("-", "")), seed])
    weather = cfg["renewable_forecast_error"]
    for r in sc.renewables:
        noise = _ar1_noise(rng, sc.slots, weather["wind_sigma" if r.kind == "wind" else "pv_sigma"])
        r.forecast_mw = np.clip(r.available_mw * (1 + weather.get("bias", 0) + noise), 0, r.capacity_mw)
    load = cfg["load"]
    noise = _ar1_noise(rng, sc.slots, load["forecast_noise_sigma"])
    sc.base_load_forecast_mw = np.maximum(0, sc.base_load_mw * (1 + load["forecast_bias"] + noise[:, None]))
    sc.metadata.update(renewable_forecast_error=True, forecast_error_seed=seed,
                       task_source="held-out Alibaba v2020 cohort")
    return cfg, sc


def masked_copy(sc):
    view = copy.deepcopy(sc)
    view.base_load_mw = sc.base_load_forecast_mw.copy()
    view.base_q_mvar = view.base_load_mw * (sc.net.qd / np.maximum(sc.net.pd, 1e-9))
    for r in view.renewables:
        r.available_mw = r.forecast_mw.copy()
    return view


def schedule(cfg, sc, ref, mode, information):
    require(information in INFORMATION, "invalid information set")
    view = masked_copy(sc)
    solve = runner.solve_horizon
    revealed = set()

    def reveal_then_solve(config, local, inp, **kwargs):
        if inp.mode == "id":
            t = int(inp.horizon[0])
            stop = sc.slots if information == "perfect" else t + 1
            local.base_load_mw[t:stop] = sc.base_load_mw[t:stop]
            local.base_q_mvar[t:stop] = sc.base_q_mvar[t:stop]
            for dst, src in zip(local.renewables, sc.renewables):
                dst.available_mw[t:stop] = src.available_mw[t:stop]
            revealed.add(t)
        return solve(config, local, inp, **kwargs)

    # One worker per process, never patch a shared thread or a main-run driver.
    with patch.object(runner, "solve_horizon", reveal_then_solve):
        result = treatment(cfg, view, ref, mode)
    if not result.get("failed"):
        require(revealed == set(range(sc.slots)), "missing ID measurements")
    return result


def cell(job):
    date, seed, information, mode, signature = job
    logging.disable(logging.WARNING)
    cfg, sc = scenario(date, seed, DEST / "forecast_tasks.csv")
    name = f"{date}_{seed}_{information}"
    path = DEST / "forecast" / name / mode
    path.mkdir(exist_ok=True, parents=True)
    ref = fixed_reference(sc)
    row = dict(group="forecast", case=name, date=date, error_seed=seed, information=information,
               treatment=mode, protocol=signature, input_hash=fingerprint(sc), eligible=False,
               requested_mwh=sum(t.energy_mwh for t in sc.tasks), status="no_fixed_reference")
    if mode == "S0":
        write_json(path / "input.json", dict(
            date=date, seed=seed, tasks=[asdict(t) for t in sc.tasks], sites=sc.sites, slots=sc.slots,
            base_load=sc.base_load_mw, forecast_load=sc.base_load_forecast_mw,
            available=[r.available_mw for r in sc.renewables], forecast=[r.forecast_mw for r in sc.renewables],
            interactive=sc.interactive_mwh, capacity=ref[1] if ref else None,
            profile=ref[0] if ref else None))
    if ref is not None:
        result = schedule(cfg, sc, ref, mode, information)
        if result.get("failed"):
            write_json(path / "runtime.json", result["runtime"])
            row.update(status="day_ahead_failed", reason=result["reason"])
        else:
            raw = dict(row, status="executed")
            raw.update(evidence(path, sc, result, ref[0]))
            raw["eligible"] = audit_executed(sc, ref, mode, path, raw)
            write_json(path / "candidate.json", raw)
            status, hourly = verify_day(cfg, sc, raw, read_csv(path / "slots.csv"),
                                        read_csv(path / "dispatch.csv"))
            write_csv(path / "ac.csv", hourly, list(dict.fromkeys(k for r in hourly for k in r)))
            row.update(status="executed", candidate_eligible=raw["eligible"],
                       **{k: raw[k] for k in ("batch_executed_mwh", "tasks_on_time", "p95_start_wait_h",
                                              "time_limit_solves", "dc_energy_mwh", "da_status",
                                              "failure_fallback_slots", "interactive_shed_mwh")})
            row.update(status)
    write_json(path / "result.json", row)
    return row


def paired_rows(rows):
    pairs = []
    for date in DATES:
        for seed in SEEDS:
            group = [r for r in rows if r["date"] == date and r["error_seed"] == seed]
            require(len(group) == 4 and len({r["input_hash"] for r in group}) == 1, "unmatched forecasts")
            for information in INFORMATION:
                arms = {r["treatment"]:r for r in group if r["information"] == information}
                a, b = arms["S0"], arms["S4"]
                matched = a["eligible"] and b["eligible"]
                pair = dict(date=date, seed=seed, information=information, paired=matched,
                            s0_status=a["status"], s4_status=b["status"],
                            s0_eligible=a["eligible"], s4_eligible=b["eligible"])
                for k in ("curtailment_mwh", "emissions_t", "total_cost_cny", "p95_start_wait_h"):
                    pair["delta_" + k] = b[k] - a[k] if matched else None
                pairs.append(pair)
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 17))
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    design = prepare_sample(DEST)
    print("Holdout job count, MWh:", design["n_jobs"], design["sample_mwh"], flush=True)
    if args.prepare_only:
        return
    signature = digest(DEST / "forecast_design.json")
    jobs = [(d, s, i, m, signature) for d in DATES for s in SEEDS for i in INFORMATION for m in ("S0", "S4")]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = []
        for r in pool.map(cell, jobs):
            rows.append(r)
            print(r["case"], r["treatment"], r["status"], r["eligible"], flush=True)
    pairs = paired_rows(rows)
    write_csv(DEST / "forecast.csv", rows, list(dict.fromkeys(k for row in rows for k in row)))
    write_csv(DEST / "forecast_pairs.csv", pairs)


if __name__ == "__main__":
    main()
