"""Sensitivity analyses of Section 4.3 (Fig. 16-19 of the paper).

Each sweep re-runs the complete two-stage procedure for the proposed method
(Case 8) and for the conventional dispatch (Case 1), and reports operating cost,
carbon emission responsibility, the complementarity metric and the relative
change, which is what Fig. 16-19 plot.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C, profiles, runner
from .ieee14 import DcNetwork

ROOT = Path(__file__).resolve().parents[2]
TABLES = ROOT / "results" / "tables"


@dataclass
class Point:
    cost: float
    carbon: float
    comp: float
    curt: float


@contextlib.contextmanager
def _patched(**kw):
    """Temporarily override module-level parameters (used by the sweeps)."""
    old = {k: getattr(C, k) for k in kw}
    try:
        for k, v in kw.items():
            setattr(C, k, v)
        yield
    finally:
        for k, v in old.items():
            setattr(C, k, v)


def _run(net, case_id, *, x, y, pv, exo) -> Point:
    m, _ = runner.evaluate(net, case_id, x=x, y=y, pv_avail=pv, exogenous=exo)
    return Point(cost=m.operating_cost, carbon=m.carbon_responsibility,
                 comp=m.complementarity, curt=m.curtailment_rate)


def _both(net, *, x, y, pv, exo) -> tuple[Point, Point]:
    return (_run(net, 8, x=x, y=y, pv=pv, exo=exo),
            _run(net, 1, x=x, y=y, pv=pv, exo=exo))


def _row(new: Point, conv: Point, **extra) -> dict:
    d = dict(cost_new=new.cost, cost_conv=conv.cost,
             carbon_new=new.carbon, carbon_conv=conv.carbon,
             comp_new=new.comp, comp_conv=conv.comp,
             curt_new=new.curt, curt_conv=conv.curt,
             saving_pct=100 * (conv.cost - new.cost) / conv.cost,
             carbon_pct=100 * (new.carbon - conv.carbon) / conv.carbon,
             comp_pct=100 * (new.comp - conv.comp) / conv.comp)
    d.update(extra)
    return d


def studies(net: DcNetwork, *, verbose: bool = True) -> dict[str, pd.DataFrame]:
    exo = profiles.bus_demand_mw()
    x0, y0 = profiles.arrivals()
    pv0 = profiles.idc_pv_availability()
    out: dict[str, pd.DataFrame] = {}

    # ---------------- Fig. 16 : carbon price, +-30 % .. +50 % -------------
    rows = []
    base = C.CARBON_PRICE
    for pct in (-30, -15, 0, 15, 30, 50):
        with _patched(CARBON_PRICE=base * (1 + pct / 100.0)):
            new, conv = _both(net, x=x0, y=y0, pv=pv0, exo=exo)
        rows.append(_row(new, conv, pct=pct, price=base * (1 + pct / 100.0)))
        if verbose:
            print(f"    carbon price {pct:+3d}%  cost={new.cost:,.0f}  "
                  f"carbon={new.carbon:6.2f}  comp={new.comp:.4f}", flush=True)
    out["carbon_price"] = pd.DataFrame(rows)

    # ---------------- Fig. 17 : batch delay window ------------------------
    rows = []
    for delay in (0, 1, 2, 3, 4, 6):
        with _patched(BATCH_DELAY_MAX=delay):
            new, conv = _both(net, x=x0, y=y0, pv=pv0, exo=exo)
        rows.append(_row(new, conv, delay=delay))
        if verbose:
            print(f"    delay {delay} h  cost={new.cost:,.0f}  "
                  f"carbon={new.carbon:6.2f}  comp={new.comp:.4f}", flush=True)
    out["delay"] = pd.DataFrame(rows)

    # ---------------- Fig. 18 : interactive share ------------------------
    rows = []
    for share in np.round(np.arange(0.0, 1.01, 0.1), 2):
        with _patched(INTERACTIVE_SHARE=float(share)):
            x, y = profiles.arrivals()
            new, conv = _both(net, x=x, y=y, pv=pv0, exo=exo)
        rows.append(_row(new, conv, share=float(share)))
        if verbose:
            print(f"    interactive share {share:.2f}  cost={new.cost:,.0f}  "
                  f"carbon={new.carbon:6.2f}  comp={new.comp:.4f}", flush=True)
    out["interactive"] = pd.DataFrame(rows)

    # ---------------- Fig. 19 : renewable penetration -------------------
    # The installed mix is rebalanced so that the *total* capacity stays at the
    # 85 MW of Table 1: scaling renewables up shrinks the fossil fleet, which
    # keeps every sweep point feasible and makes the sweep a genuine change of
    # the generation mix rather than of the system size.
    rows = []
    base_wt = C.GENERATORS[8]["cap"]
    base_st = C.GENERATORS[3]["cap"]
    base_idcpv = C.Q_PV
    base_coal = C.GENERATORS[1]["cap"]
    base_gas = C.GENERATORS[2]["cap"]
    # the 85 MW of Table 1 is the *grid* fleet (the IDC PV is behind the meter)
    grid_total = base_coal * 2 + base_gas + base_st + base_wt
    re_grid_base = base_st + base_wt
    fos_base = base_coal * 2 + base_gas
    for pct in (10, 20, 30, 40, 50, 60, 70, 80, 90):
        scale = _scale_for_penetration(pct, exo)
        re_grid = re_grid_base * scale
        # never shrink the fossil fleet below its Table-1 size: otherwise the
        # evening peak cannot be served once the PV fleet is scaled down
        fos_new = max(fos_base, grid_total - re_grid)
        C.GENERATORS[8]["cap"] = base_wt * scale
        C.GENERATORS[3]["cap"] = base_st * scale
        C.Q_PV = base_idcpv * scale
        C.GENERATORS[1]["cap"] = base_coal * (fos_new / fos_base)
        C.GENERATORS[2]["cap"] = base_gas * (fos_new / fos_base)
        try:
            pv = profiles.idc_pv_availability()
            new, conv = _both(net, x=x0, y=y0, pv=pv, exo=exo)
            rows.append(_row(new, conv, penetration=pct, scale=scale,
                             re_capacity=re_grid, fossil_capacity=fos_new))
            if verbose:
                print(f"    penetration {pct:2d}%  scale={scale:.2f}  "
                      f"RE={re_grid:5.1f} MW  fossil={fos_new:5.1f} MW  "
                      f"cost={new.cost:,.0f}  carbon={new.carbon:6.2f}  "
                      f"comp={new.comp:.4f}", flush=True)
        finally:
            C.GENERATORS[8]["cap"] = base_wt
            C.GENERATORS[3]["cap"] = base_st
            C.Q_PV = base_idcpv
            C.GENERATORS[1]["cap"] = base_coal
            C.GENERATORS[2]["cap"] = base_gas
    out["penetration"] = pd.DataFrame(rows)

    TABLES.mkdir(parents=True, exist_ok=True)
    for k, v in out.items():
        v.to_csv(TABLES / f"sensitivity_{k}.csv", index=False)
    return out


def _scale_for_penetration(pct: float, exo: np.ndarray,
                           lo: float = 0.10, hi: float = 6.0) -> float:
    """Capacity multiplier that makes the *available* renewable energy cover
    `pct` percent of the exogenous daily demand."""
    demand = float(exo.sum())
    pv0, wind0 = profiles.grid_renewable_availability()
    base = float(pv0.sum() + wind0.sum() + profiles.idc_pv_availability().sum())
    if base <= 0:
        return 1.0
    return float(np.clip(demand * pct / 100.0 / base, lo, hi))
