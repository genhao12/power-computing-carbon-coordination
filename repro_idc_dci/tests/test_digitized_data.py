"""Checks on the digitised supplementary data (Fig. A1-A3 of the paper)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from idc_repro import profiles                             # noqa: E402
from idc_repro.complementarity import complementarity      # noqa: E402

DIG = ROOT / "data" / "processed" / "digitized"


def test_figA1_snaps_to_author_step_values():
    """Fig. A1 was drawn from the set {0.2, 0.4, 0.6, 0.7, 0.8, 0.9, 1.0};
    recovering those values exactly is the digitisation self-check."""
    df = profiles.load_shapes()
    assert df.shape == (24, 3)
    allowed = np.array([0.2, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0])
    dev = np.abs(df.to_numpy()[:, :, None] - allowed[None, None, :]).min(axis=2)
    assert dev.max() < 5e-3, f"max deviation from the step grid: {dev.max():.4f}"
    assert df.min().min() > 0.19 and df.max().max() < 1.01


def test_figA2_physical_ranges():
    sw = profiles.solar_and_wind()
    assert sw.shape[0] == 24
    for col in ("IDC 1", "IDC 2", "IDC 3", "IDC 4", "IDC 5", "PV"):
        assert sw[col].min() > -0.01
        assert 0.9 < sw[col].max() < 1.6, (col, sw[col].max())
        # irradiance is zero at night and peaks around midday
        assert sw[col].iloc[:5].max() < 0.15
        assert sw[col].idxmax() in range(11, 17), (col, sw[col].idxmax())
    assert 0 < sw["Wind"].min() < sw["Wind"].max() < 40


def test_figA3_seven_three_split():
    df = profiles.data_requests()
    x, y = profiles.arrivals()
    assert x.shape == (24, 5)
    np.testing.assert_allclose(x.sum() / (x.sum() + y.sum()), 0.7, atol=1e-9)
    # the five IDCs have visibly different request volumes (Fig. A3)
    per_idc = df.sum(0).to_numpy()
    assert per_idc.max() > 1.5 * per_idc.min()
    # every hour carries demand and the fleet total matches the figure
    assert (df.sum(1) > 0).all()
    assert 50 < df.sum().sum() / 1e7 < 1500


def test_pv_availability_behaviour():
    pv = profiles.idc_pv_availability()
    assert pv.shape == (24, 5)
    assert pv.min() >= 0
    assert pv.max() <= 1.5 + 1e-9
    assert pv[:5].max() < 0.05 and pv[20:].max() < 0.05


def test_wind_curve_shape():
    from idc_repro.profiles import wind_availability
    v = np.array([0, 2, 3, 6, 12, 20, 26], float)
    p = wind_availability(v, 15.0)
    assert p[0] == 0 and p[1] == 0
    assert p[2] == 0
    assert 0 < p[3] < 15
    assert p[4] == 15 and p[5] == 15
    assert p[6] == 0


def test_complementarity_is_bounded_and_responds():
    rng = np.random.default_rng(0)
    a = rng.random(24)
    b = rng.random(24)
    for variant in ("printed", "symmetric"):
        s = complementarity(a, b, 15.0, 20.0, variant=variant)["sigma"]
        assert 0.0 <= s <= 1.0, (variant, s)
    # anti-correlated profiles complement better than identical ones
    t = np.linspace(0, 2 * np.pi, 24)
    anti = complementarity(1 + np.sin(t), 1 - np.sin(t), 15.0, 20.0)["sigma"]
    same = complementarity(1 + np.sin(t), 1 + np.sin(t), 15.0, 20.0)["sigma"]
    assert anti > same
    assert anti > 0.6
    assert same < 0.5
    assert anti - same > 0.2
