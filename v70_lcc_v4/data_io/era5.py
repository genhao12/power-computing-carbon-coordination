# -*- coding: utf-8 -*-
"""ERA5 hourly input via the public Open-Meteo archive API.

The design document asks for Copernicus ERA5.  This machine currently has no CDS
API credentials, so the first implementation uses Open-Meteo's public ERA5
archive (ERA5/ERA5-Land reanalysis), with the provider and endpoint recorded in
the data manifest.  It can be replaced by raw CDS NetCDF/CSV without changing
the model interface.

Coordinates follow the design document table 2:
  wind system 41.00N,113.00E; PV system 37.75N,106.00E;
  IDC PV 39/117, 31/121, 23/113.25.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from ..scenario import _ar1_noise, build_scenario
from ..scenario_public import _load_tasks, pv_power_pu, wind_power_pu

API = "https://archive-api.open-meteo.com/v1/archive"
COORDS = {
    "wind_system": (41.00, 113.00),
    "pv_system": (37.75, 106.00),
    "pv_idc1": (39.00, 117.00),
    "pv_idc2": (31.00, 121.00),
    "pv_idc3": (23.00, 113.25),
}
DATE_LIST = [
    # winter 12
    "2023-01-04", "2023-01-11", "2023-01-14", "2023-01-19", "2023-01-20",
    "2023-02-08", "2023-02-09", "2023-02-12", "2023-12-17", "2023-12-19",
    "2023-12-24", "2023-12-31",
    # spring 13
    "2023-03-02", "2023-03-17", "2023-03-19", "2023-03-26", "2023-03-27",
    "2023-03-30", "2023-04-10", "2023-04-21", "2023-04-25", "2023-05-08",
    "2023-05-21", "2023-05-22", "2023-05-25",
    # summer 13
    "2023-06-17", "2023-06-27", "2023-07-01", "2023-07-04", "2023-07-06",
    "2023-07-19", "2023-07-22", "2023-07-31", "2023-08-02", "2023-08-16",
    "2023-08-18", "2023-08-21", "2023-08-22",
    # autumn 12
    "2023-09-04", "2023-09-07", "2023-09-13", "2023-09-14", "2023-09-22",
    "2023-10-03", "2023-10-08", "2023-11-13", "2023-11-19", "2023-11-21",
    "2023-11-23", "2023-11-24",
]


def _cache_path(cache_dir, key, start, end):
    return Path(cache_dir) / ("%s_%s_%s.json" % (key, start, end))


def fetch_point(lat, lon, start="2023-01-01", end="2023-12-31", cache_dir="data_raw/era5"):
    """Fetch/cache one ERA5 point as hourly wind100, GHI and 2 m temperature."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = "%.4f_%.4f" % (lat, lon)
    path = _cache_path(cache_dir, key, start, end)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": start, "end_date": end,
        "hourly": "wind_speed_100m,shortwave_radiation,temperature_2m",
        "wind_speed_unit": "ms", "timezone": "Asia/Shanghai",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "v70_lcc_v4/1.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def fetch_all(cache_dir="data_raw/era5", start="2023-01-01", end="2023-12-31"):
    return {k: fetch_point(lat, lon, start, end, cache_dir)
            for k, (lat, lon) in COORDS.items()}


def _hourly(data, var, date):
    times = pd.to_datetime(data["hourly"]["time"])
    values = np.asarray(data["hourly"][var], dtype=float)
    mask = times.strftime("%Y-%m-%d") == date
    return values[mask]


def build_era5_scenario(cfg, date, tasks_csv="data_processed/alibaba_v2020_24h.csv",
                        energy_scale=1.0, cache_dir="data_raw/era5",
                        name=None, forecast_error=False):
    """Build a Scenario using ERA5-via-Open-Meteo renewables for one date.

    ``forecast_error=True`` adds the same AR(1) day-ahead renewable forecast
    error used by the synthetic base scenario (``cfg["renewable_forecast_error"]``),
    so a perfect-forecast advantage cannot leak into the risk-aware comparison.
    """
    if date not in DATE_LIST:
        raise ValueError("date not in frozen 50-day list: %s" % date)
    raw = {k: fetch_point(lat, lon, "2023-01-01", "2023-12-31", cache_dir)
           for k, (lat, lon) in COORDS.items()}
    wind_speed = _hourly(raw["wind_system"], "wind_speed_100m", date)
    ghi_pv = _hourly(raw["pv_system"], "shortwave_radiation", date)
    temp_pv = _hourly(raw["pv_system"], "temperature_2m", date)
    wind_pu = wind_power_pu(wind_speed)
    pv_pu = pv_power_pu(ghi_pv / 1000.0, temp_pv)      # GHI W/m2 -> kW/m2
    idc_ghi = []
    idc_temp = []
    for key in ("pv_idc1", "pv_idc2", "pv_idc3"):
        idc_ghi.append(_hourly(raw[key], "shortwave_radiation", date))
        idc_temp.append(_hourly(raw[key], "temperature_2m", date))
    idc_ghi = np.mean(np.vstack(idc_ghi), axis=0)
    idc_temp = np.mean(np.vstack(idc_temp), axis=0)
    idc_pu = pv_power_pu(idc_ghi / 1000.0, idc_temp)

    sc = build_scenario(cfg, name=name or ("era5_" + date.replace("-", "")),
                        seed=cfg["seed"])
    T = sc.slots
    rng = np.random.default_rng(int(date.replace("-", "")) + int(cfg["seed"]))
    err_cfg = cfg.get("renewable_forecast_error", {})
    for ren in sc.renewables:
        pu = wind_pu if ren.kind == "wind" else (pv_pu if ren.name == "PV1" else idc_pu)
        actual = np.clip(float(ren.capacity_mw) * pu[:T], 0.0, float(ren.capacity_mw))
        ren.available_mw = actual
        if forecast_error:
            sigma = float(err_cfg.get("wind_sigma" if ren.kind == "wind" else "pv_sigma", 0.0))
            noise = _ar1_noise(rng, T, sigma)
            fc = np.clip(actual * (1.0 + float(err_cfg.get("bias", 0.0)) + noise),
                         0.0, float(ren.capacity_mw))
            ren.forecast_mw = fc
        else:
            ren.forecast_mw = actual.copy()
    tasks = _load_tasks(tasks_csv, energy_scale=energy_scale, slots=T, sites=sc.sites)
    sc.tasks = tasks
    sc.metadata.update({
        "data_source": "ERA5 via Open-Meteo archive (ERA5/ERA5-Land reanalysis)",
        "date_utc8": date,
        "renewable_source": "ERA5 wind100/GHI/temp2m at design-document coordinates",
        "task_source": "Alibaba cluster-trace-gpu-v2020 30-job sample",
        "task_energy_scale": float(energy_scale),
        "task_origin_buses": {s["name"]: int(s["bus"]) for s in sc.sites},
        "total_renewable_available_mwh": float(sum(r.available_mw.sum() for r in sc.renewables) * sc.dt),
        "renewable_forecast_error": bool(forecast_error),
        "renewable_forecast_error_cfg": dict(err_cfg) if forecast_error else {},
        "n_tasks": len(tasks),
        "total_batch_mwh": float(sum(t.energy_mwh for t in tasks)),
    })
    return sc
