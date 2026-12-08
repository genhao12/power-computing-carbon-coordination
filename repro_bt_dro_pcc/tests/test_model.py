"""Model-consistency tests for the centralised fast-timescale problem (8 items)."""

import numpy as np
import pytest

from bt_dro import config as C


def _balance_residual(sol, ds):
    a = sol.arrays
    T, n_mg = C.HORIZON, len(C.MGS)
    res = np.zeros((n_mg, T))
    for m in range(n_mg):
        dc = [d for d, dcs in enumerate(C.DCS) if dcs.mg == m]
        for t in range(T):
            lhs = (a["Pgen"][m, t] + a["Pren"][m, t] + a["Pdis"][m, t] + a["Pbuy"][m, t]
                   + a["Pin"][m, t])
            rhs = (ds["load_nom"][m, t] + a["Pch"][m, t] + a["Psell"][m, t]
                   + a["Pout"][m, t] + sum(a["P_DC"][d, t] for d in dc))
            res[m, t] = lhs - rhs
    return res


def test_power_balance(sol1, ds):
    assert np.max(np.abs(_balance_residual(sol1, ds))) < 1e-5


def test_mutual_support_balanced(sol1):
    a = sol1.arrays
    assert abs(a["Pin"].sum() - a["Pout"].sum()) < 1e-5
    for m, mg in enumerate(C.MGS):
        assert np.all(a["Pin"][m] <= mg.pex_max + 1e-6)
        assert np.all(a["Pout"][m] <= mg.pex_max + 1e-6)


def test_storage_dynamics(sol1):
    a = sol1.arrays
    for m, mg in enumerate(C.MGS):
        assert abs(a["SOC"][m, 0] - mg.soc0) < 1e-6
        for t in range(1, C.HORIZON):
            lhs = a["SOC"][m, t] * mg.eess
            rhs = (a["SOC"][m, t - 1] * mg.eess
                   + C.DT * (mg.eta_ch * a["Pch"][m, t] - a["Pdis"][m, t] / mg.eta_dis))
            assert abs(lhs - rhs) < 1e-4
        assert np.all(a["SOC"][m] >= 0.1 - 1e-6)
        assert np.all(a["SOC"][m] <= 0.9 + 1e-6)


def test_workload_conservation(sol1, ds):
    a = sol1.arrays
    for d, dc in enumerate(C.DCS):
        for t in range(C.HORIZON):
            served_int = a["nu"][d, :, t].sum()
            assert abs(ds["arr_int_nom"][d, t] - served_int - a["wdrop_int"][d, t]) < 1.0
            served_bat = sum(v for (dd, dst, t0, tau), v in a["q"].items()
                             if dd == d and t0 == t)
            assert abs(ds["arr_bat_nom"][d, t] - served_bat - a["wdrop_bat"][d, t]) < 1.0


def test_capacity(sol1, servers):
    a = sol1.arrays
    for d in range(len(C.DCS)):
        cap = 3600.0 * C.DT * C.SERVER_MU * servers[d]
        assert np.all(a["Wproc"][d] <= cap + 1e-3)


def test_dc_power_model(sol1, servers):
    a = sol1.arrays
    for d, dc in enumerate(C.DCS):
        expect = dc.pue * (C.SERVER_P_IDLE * servers[d]
                           + C.SERVER_P_PEAK / (3600.0 * C.DT * C.SERVER_MU)
                           * a["Wproc"][d])
        assert np.max(np.abs(a["P_DC"][d] - expect)) < 1e-5


def test_objective_reconstruction(sol1):
    c = sol1.costs
    recomputed = (c["buy"] - c["sell"] + c["gen"] + c["ess"] + c["stf"]
                  + c["reserve"] + C.W_CARBON * c["carbon_proc"] + C.W_SLA * c["sla"])
    assert abs(recomputed - sol1.objective) < 1e-3 * max(abs(sol1.objective), 1.0)


def test_prices_finite(sol1):
    assert sol1.prices is not None
    assert np.all(np.isfinite(sol1.prices))
    assert sol1.prices.max() > 0


def test_carbon_entitlement_balance(sol4, ds, quotas):
    a = sol4.arrays
    for m, mg in enumerate(C.MGS):
        emis = sum((C.GRID_EF[t] * a["Pbuy"][m, t] + mg.ef_gen * a["Pgen"][m, t]) * C.DT
                   for t in range(C.HORIZON))
        cap = quotas[m] + a["B_CER"][m].sum() + C.GAMMA_TGC * a["B_TGC"][m].sum()
        assert emis <= cap + 1e-3
