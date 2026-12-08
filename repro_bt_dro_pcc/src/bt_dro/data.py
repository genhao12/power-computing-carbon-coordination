"""Nominal profiles and multi-source uncertainty scenarios.

The paper does not publish the test-system data.  This module generates a fixed,
seeded reconstruction of the five-microgrid / five-datacenter input set:

* nominal (forecast) non-DC load, renewable availability and workload arrivals;
* |N_train| synchronized samples per period drawn from a correlated generative
  model (spatial weather correlation, cross-DC workload correlation, hourly AR(1)
  noise), used to build the empirical distribution of Eq. (24);
* |N_test| independent out-of-sample samples used only for the reliability
  evaluation of Fig. 12 / Fig. 14 (never seen by the optimizer).

Everything is written once to ``data/dataset.npz`` so that every experiment in
the package is bit-reproducible.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from . import config as C


def _diurnal(base_shape: np.ndarray, shift: int) -> np.ndarray:
    return np.roll(base_shape, shift)


def nominal_profiles() -> dict[str, np.ndarray]:
    """Forecast profiles used by the deterministic cases (Cases 1-4)."""
    n_mg, n_dc, T = len(C.MGS), len(C.DCS), C.HORIZON
    load = np.zeros((n_mg, T))
    ren = np.zeros((n_mg, T))
    arr_int = np.zeros((n_dc, T))
    arr_bat = np.zeros((n_dc, T))

    for m, mg in enumerate(C.MGS):
        load[m] = mg.load_peak * mg.load_profile
        mix = mg.ren_pv_share * C.PV_SHAPE + (1.0 - mg.ren_pv_share) * C.WIND_SHAPE
        ren[m] = mg.ren_cap * mix

    for d, dc in enumerate(C.DCS):
        ishape = _diurnal(C.DC_INTERACTIVE_SHAPE, dc.int_shape_shift)
        arr_int[d] = 0.42 * C.SERVER_MU_H * dc.s_max * ishape
        arr_bat[d] = 0.33 * C.SERVER_MU_H * dc.s_max * C.DC_BATCH_SHAPE

    return dict(load=load, ren=ren, arr_int=arr_int, arr_bat=arr_bat)


def _ar1(shape, rng: np.random.Generator, rho: float) -> np.ndarray:
    """Standardised AR(1) series along the last axis."""
    T = shape[-1]
    x = np.empty(shape)
    x[..., 0] = rng.standard_normal(shape[:-1])
    s = np.sqrt(1.0 - rho ** 2)
    for t in range(1, T):
        x[..., t] = rho * x[..., t - 1] + s * rng.standard_normal(shape[:-1])
    return x


def simulate_days(n_days: int, seed: int) -> dict[str, np.ndarray]:
    """Draw ``n_days`` full-day realisations of every uncertain quantity.

    Returns arrays with shape ``(n_days, n_entities, HORIZON)`` in physical units.
    """
    rng = np.random.default_rng(seed)
    nom = nominal_profiles()
    n_mg, n_dc, T = len(C.MGS), len(C.DCS), C.HORIZON

    # --- weather factors: common + idiosyncratic, AR(1) in time -----------------
    common = _ar1((n_days, 1, T), rng, C.AR_RHO)
    idio = _ar1((n_days, n_mg, T), rng, C.AR_RHO)
    w = np.sqrt(C.CORR_SPATIAL) * common + np.sqrt(1.0 - C.CORR_SPATIAL) * idio

    load = nom["load"][None, :, :] * (1.0 + C.LOAD_SIGMA * w)
    load = np.clip(load, 0.0, None)

    ren_shape = nom["ren"][None, :, :]
    ren_noise = np.sqrt(C.CORR_SPATIAL) * _ar1((n_days, 1, T), rng, C.AR_RHO) + \
        np.sqrt(1.0 - C.CORR_SPATIAL) * _ar1((n_days, n_mg, T), rng, C.AR_RHO)
    ren = ren_shape * (1.0 + C.REN_SIGMA * ren_noise)
    ren = np.clip(ren, 0.0, np.asarray([mg.ren_cap for mg in C.MGS])[None, :, None])

    # --- workload factors: shared daily level + DC-specific hourly AR(1) ---------
    wl_common = _ar1((n_days, 1, T), rng, C.AR_RHO)
    wl_idio = _ar1((n_days, n_dc, T), rng, C.AR_RHO)
    wl = np.sqrt(C.CORR_WORKLOAD) * wl_common + np.sqrt(1.0 - C.CORR_WORKLOAD) * wl_idio

    day_level = rng.standard_normal((n_days, n_dc, 1))
    day_level = np.sqrt(C.CORR_WORKLOAD) * day_level.mean(axis=1, keepdims=True) + \
        np.sqrt(1.0 - C.CORR_WORKLOAD) * day_level

    arr_int = nom["arr_int"][None, :, :] * (1.0 + C.ARR_INT_SIGMA * (0.5 * day_level + wl))
    arr_bat = nom["arr_bat"][None, :, :] * (1.0 + C.ARR_BAT_SIGMA * (0.5 * day_level + wl))
    arr_int = np.clip(arr_int, 0.0, None)
    arr_bat = np.clip(arr_bat, 0.0, None)

    return dict(load=load, ren=ren, arr_int=arr_int, arr_bat=arr_bat)


def build_dataset(force: bool = False) -> dict[str, np.ndarray]:
    """Create (or load) the cached dataset with train / test scenario splits."""
    C.DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = C.DATA_DIR / "dataset.npz"
    if path.exists() and not force:
        return dict(np.load(path))

    nom = nominal_profiles()
    n_train, n_test = C.N_TRAIN, C.N_TEST
    days = simulate_days(n_train + n_test, C.SEED_DATA)

    out: dict[str, np.ndarray] = {}
    for key, arr in days.items():
        for tag, sl in (("train", slice(0, n_train)), ("test", slice(n_train, None))):
            out[f"{key}_{tag}"] = arr[sl]
    for key, arr in nom.items():
        out[f"{key}_nom"] = arr

    # Per-period standard deviations from the training sample (used to put the
    # Wasserstein samples in standardised coordinates, Section 4.1).
    for key in ("load", "ren", "arr_int", "arr_bat"):
        out[f"{key}_std"] = out[f"{key}_train"].std(axis=0)
        out[f"{key}_mean"] = out[f"{key}_train"].mean(axis=0)

    np.savez_compressed(path, **out)
    return out


def uncertainty_vector(day: dict[str, np.ndarray]) -> np.ndarray:
    """Stack one day of samples into the joint uncertainty vector of Eq. (23).

    Returns shape (HORIZON, 4*n_entity) -- layout: load(n_mg), ren(n_mg),
    arr_int(n_dc), arr_bat(n_dc).
    """
    parts = [day["load"], day["ren"], day["arr_int"], day["arr_bat"]]
    return np.concatenate(parts, axis=1)


if __name__ == "__main__":  # quick magnitude check
    ds = build_dataset(force=True)
    nom = nominal_profiles()
    print("daily non-DC load per MG (MWh):", nom["load"].sum(axis=1).round(1))
    print("daily renewable availability per MG (MWh):", nom["ren"].sum(axis=1).round(1))
    print("daily interactive arrivals (Mreq):", (nom["arr_int"].sum(axis=1) / 1e6).round(1))
    print("daily batch arrivals (Mreq):", (nom["arr_bat"].sum(axis=1) / 1e6).round(1))
    print("train samples:", ds["load_train"].shape, "test samples:", ds["load_test"].shape)
    for d, dc in enumerate(C.DCS):
        cap = C.SERVER_MU * 0.9 * dc.s_max * np.ones(C.HORIZON)
        peak = (nom["arr_int"][d] + nom["arr_bat"][d]).max()
        print(f"{dc.name}: peak arrivals {peak/1e6:.2f} Mreq/h, "
              f"capacity at fixed S ({int(0.9*dc.s_max)}) {cap[0]/1e6:.2f} Mreq/h, "
              f"peak/cap {peak/cap[0]:.2f}")
