"""Consistency checks that must hold for any run of the reproduction."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from idc_repro import config as C, profiles, twostage          # noqa: E402
from idc_repro.ieee14 import DcNetwork, solve_dc_opf            # noqa: E402
from idc_repro.cef import check_carbon_conservation, nodal_carbon_intensity  # noqa: E402


@pytest.fixture(scope="session")
def net() -> DcNetwork:
    return DcNetwork.build()


@pytest.fixture(scope="session")
def inputs():
    return dict(x=profiles.arrivals()[0], y=profiles.arrivals()[1],
                pv=profiles.idc_pv_availability(),
                exo=profiles.bus_demand_mw())


@pytest.fixture(scope="session")
def case8(net, inputs):
    return twostage.run(net, C.CASES[8], exogenous=inputs["exo"],
                        x=inputs["x"], y=inputs["y"], pv_avail=inputs["pv"])


# ---------------------------------------------------------------------------
# grid side
# ---------------------------------------------------------------------------
def test_dc_opf_balance_and_limits(net):
    load = profiles.bus_demand_mw()[12]
    pv, wind = profiles.grid_renewable_availability()
    avail = np.array([20.0, 10.0, pv[12], 20.0, wind[12]])
    res = solve_dc_opf(net, load, avail)
    assert abs(res.p_gen.sum() - load.sum()) < 1e-6
    assert np.abs(res.flow).max() <= C.LINE_RATING_MW + 1e-6
    assert np.all(res.p_gen >= -1e-9)
    assert np.all(res.p_gen <= res.p_avail + 1e-9)


def test_cef_conservation(net):
    load = profiles.bus_demand_mw()[12]
    pv, wind = profiles.grid_renewable_availability()
    avail = np.array([20.0, 10.0, pv[12], 20.0, wind[12]])
    res = solve_dc_opf(net, load, avail)
    e = nodal_carbon_intensity(res.flow, res.p_gen)
    err = check_carbon_conservation(e, load, res.p_gen)
    assert err < 1e-6, f"CEF does not close: {err}"
    assert np.all(e >= -1e-9)
    assert np.all(e <= max(g["ci"] for g in C.GENERATORS.values()) + 1e-9)


def test_pv_node_is_carbon_free_at_noon(case8):
    """Bus 3 hosts the 20 MW PV station; around midday no fossil power should
    flow into it, so its intensity must be ~0."""
    e = case8.grid.e_bus
    assert e[12:15, 2].max() < 0.05


# ---------------------------------------------------------------------------
# IDC side
# ---------------------------------------------------------------------------
def test_data_conservation(case8, inputs):
    idc = case8.idc
    x = inputs["x"]
    np.testing.assert_allclose(idc.u_in.sum(1), x.sum(1), rtol=1e-6, atol=1e-6)


def test_energy_balance_each_hour(case8, inputs):
    idc = case8.idc
    lhs = idc.p_dc + idc.p_char + idc.p_ac + idc.p_pv_curt
    rhs = idc.p_grid + idc.p_disc + idc.p_pv
    np.testing.assert_allclose(lhs, rhs, rtol=1e-6, atol=1e-6)


def test_heat_balance(case8):
    idc = case8.idc
    np.testing.assert_allclose(idc.r_ac + idc.r_melt,
                               C.IT_HEAT_EFF * idc.p_dc, rtol=1e-6, atol=1e-6)


def test_storage_bounds(case8):
    idc = case8.idc
    assert idc.soc_ees.min() >= C.EES_SOC_MIN - 1e-8
    assert idc.soc_ees.max() <= C.EES_SOC_MAX + 1e-8
    assert idc.soc_is.min() >= C.IS_SOC_MIN - 1e-8
    assert idc.soc_is.max() <= C.IS_SOC_MAX + 1e-8


def test_valley_windows(case8):
    """Charging only in valley hours, discharging only outside (Eq. 11)."""
    idc = case8.idc
    for ti, t in enumerate(C.HOURS):
        if t in C.VALLEY_HOURS:
            assert idc.p_disc[ti].max() < 1e-7
        else:
            assert idc.p_char[ti].max() < 1e-7


def test_server_limit(case8):
    idc = case8.idc
    assert np.all(idc.n_srv <= C.N_SERVERS + 1e-6)
    util = idc.z_p / (C.LAMBDA_EFF / C.REQ_PER_UNIT) / np.maximum(idc.n_srv, 1e-9)
    assert util.max() <= C.U_MAX + 1e-6


def test_batch_conservation(case8, inputs):
    """Eq. (2)/(4): the fleet must process exactly what arrives, no more and no
    less.  This is the check that catches the double counting of Eq. (1)."""
    idc = case8.idc
    x, y = inputs["x"], inputs["y"]
    assert idc.z_p.sum() == pytest.approx((x + y).sum(), rel=1e-9)


def test_deferral_horizon(case8):
    idc = case8.idc
    assert idc.w_out[-1].max() < 1e-7   # nothing may be deferred out of the horizon


# ---------------------------------------------------------------------------
# accounting
# ---------------------------------------------------------------------------
def test_cost_identity(case8):
    m = case8.grid
    idc = case8.idc
    resp = float((idc.p_grid * m.idc_intensity()).sum())
    assert resp > 0
    # Table 6 identity: operating = purchase + maintenance + start/stop + carbon
    total = idc.c_grid + idc.c_main + idc.c_startstop
    assert total > 0
    assert idc.c_main == pytest.approx(
        idc.c_main_pv + idc.c_main_ees + idc.c_main_ac + idc.c_main_is)


def test_case8_beats_case1(net, inputs):
    a = twostage.run(net, C.CASES[1], exogenous=inputs["exo"], x=inputs["x"],
                     y=inputs["y"], pv_avail=inputs["pv"])
    b = twostage.run(net, C.CASES[8], exogenous=inputs["exo"], x=inputs["x"],
                     y=inputs["y"], pv_avail=inputs["pv"])
    ca = lambda r: (r.idc.c_grid + r.idc.c_main + r.idc.c_startstop
                    + C.CARBON_PRICE * float((r.idc.p_grid * r.grid.idc_intensity()).sum()))
    assert ca(b) < ca(a)
    rb = float((b.idc.p_grid * b.grid.idc_intensity()).sum())
    ra = float((a.idc.p_grid * a.grid.idc_intensity()).sum())
    assert rb < ra
