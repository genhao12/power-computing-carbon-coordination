"""Input profiles: bus demand, PV/wind availability and IDC data arrivals.

Electricity demand uses the per-unit shapes digitised from Fig. A1, applied to
the bus-level peak demands of `config.PEAK_DEMAND_MW` (the paper only publishes
per-unit shapes, so the absolute levels are a documented reconstruction).

PV availability follows Eq. (15)-(16); wind availability uses the standard
cubic power curve.  Data arrivals come from the digitised Fig. A3.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "processed" / "digitized"


@lru_cache(maxsize=1)
def load_shapes() -> pd.DataFrame:
    """(24, 3) per-unit profiles indexed by hour = 1..24."""
    df = pd.read_csv(DATA_DIR / "figA1_load_type_profiles.csv", index_col="hour")
    return df.reindex(C.HOURS)


@lru_cache(maxsize=1)
def solar_and_wind() -> pd.DataFrame:
    """Solar irradiance kW/m2 for IDC 1..5 and the PV station, plus wind speed."""
    df = pd.read_csv(DATA_DIR / "figA2_solar_wind.csv", index_col="hour")
    return df.reindex(C.HOURS)


@lru_cache(maxsize=1)
def data_requests() -> pd.DataFrame:
    """Total request arrival rate per IDC, in units of 1e7 per hour."""
    df = pd.read_csv(DATA_DIR / "figA3_data_requests.csv", index_col="hour")
    df = df.reindex(C.HOURS)
    total = {}
    for n in range(1, 6):
        total[f"IDC {n}"] = (df[f"interactive_IDC {n}"] + df[f"batch_IDC {n}"]) * 1e7
    return pd.DataFrame(total) * 1.0


def ambient_temperature() -> np.ndarray:
    """[X] diurnal ambient temperature, degC (not published)."""
    h = np.asarray(C.HOURS, dtype=float)
    return 27.0 + 5.0 * np.cos(2 * np.pi * (h - 15.0) / 24.0)


def pv_availability(irradiance: np.ndarray, capacity_mw: float,
                    ambient: np.ndarray) -> np.ndarray:
    """PV output from Eq. (15)-(16)."""
    I = np.asarray(irradiance, dtype=float)
    I_std = C.G_STD
    ratio = I / I_std
    dT_std = C.PV_T_SURF_STD - C.PV_T_AMB_STD
    num = dT_std * ratio * (1.0 - C.PV_MODULE_EFF * (1.0 - C.PV_TEMP_COEF * C.PV_T_STD) / 0.9)
    den = 1.0 + dT_std * (C.PV_TEMP_COEF * C.PV_MODULE_EFF * I / (0.9 * I_std))
    T_surf = ambient + num / den
    p = 0.9 * capacity_mw * ratio * (1.0 + C.PV_TEMP_COEF * (T_surf - C.PV_T_STD))
    return np.clip(p, 0.0, capacity_mw)


def wind_availability(speed_ms: np.ndarray, capacity_mw: float) -> np.ndarray:
    """Standard cubic power curve, [X] because the paper gives speed only."""
    v = np.asarray(speed_ms, dtype=float)
    v_in, v_r, v_out = C.WIND_CUT_IN, C.WIND_RATED, C.WIND_CUT_OUT
    cf = np.zeros_like(v)
    mid = (v >= v_in) & (v < v_r)
    cf[mid] = ((v[mid] - v_in) / (v_r - v_in)) ** 3
    cf[(v >= v_r) & (v < v_out)] = 1.0
    return cf * capacity_mw


def bus_demand_mw() -> np.ndarray:
    """(24, 14) exogenous (non-IDC) demand, MW."""
    shapes = load_shapes()
    out = np.zeros((len(C.HOURS), 14))
    for bus, kind in C.LOAD_TYPE_OF_BUS.items():
        out[:, bus - 1] = C.PEAK_DEMAND_MW[bus] * shapes[kind].to_numpy()
    return out


def grid_renewable_availability() -> tuple[np.ndarray, np.ndarray]:
    """(pv_available 24,) and (wind_available 24,) for the grid units."""
    sw = solar_and_wind()
    ta = ambient_temperature()
    pv = pv_availability(sw["PV"].to_numpy(), C.GENERATORS[3]["cap"], ta)
    wind = wind_availability(sw["Wind"].to_numpy(), C.GENERATORS[8]["cap"])
    return pv, wind


def idc_pv_availability() -> np.ndarray:
    """(24, 5) behind-the-meter PV availability of each IDC, MW."""
    sw = solar_and_wind()
    ta = ambient_temperature()
    out = np.zeros((len(C.HOURS), 5))
    for n in range(1, 6):
        col = f"IDC {n}"
        out[:, n - 1] = pv_availability(sw[col].to_numpy(), C.Q_PV, ta)
    return out


def arrivals() -> tuple[np.ndarray, np.ndarray]:
    """Interactive x[n,t] and batch y[n,t] arrivals, in data units of 1e6 requests
    per hour (see config.REQ_PER_UNIT)."""
    tot = data_requests().to_numpy() * C.DATA_SCALE / C.REQ_PER_UNIT
    x = tot * C.INTERACTIVE_SHARE
    y = tot * (1.0 - C.INTERACTIVE_SHARE)
    return x, y
