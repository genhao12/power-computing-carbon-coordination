"""The carbon-aware two-stage iteration (Section 3.5, Fig. 3).

Stage 1  IDCs minimise operating cost under the time-of-use tariff, given no
         carbon signal.  Their aggregated demand is injected into the IEEE
         14-bus system, a DC OPF is solved for all 24 hours and the CEF model
         turns the resulting power flow into a nodal carbon intensity map
         e(k, t).
Stage 2  The same IDC MILP is re-solved with the carbon trading cost
         Eq. (35) added, using e(k, t) of the IDC buses as a parameter.

    repeat until max|e^(i+1) - e^(i)| < CV_TOL
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import config as C
from .cef import check_carbon_conservation, nodal_carbon_intensity
from .ieee14 import BRANCHES, DcNetwork, solve_dc_opf
from .model import ModelResult, build, solve
from . import profiles

_GENS = sorted(C.GENERATORS)


def bus_demand(result: ModelResult, exogenous: np.ndarray) -> np.ndarray:
    """(24, 14) total bus demand including the IDC purchases."""
    load = exogenous.copy()
    for n, bus in C.IDC_BUS.items():
        load[:, bus - 1] += result.p_grid[:, n - 1]
    return load


def grid_pv_wind_availability() -> np.ndarray:
    pv, wind = profiles.grid_renewable_availability()
    avail = np.zeros((len(C.HOURS), len(_GENS)))
    avail[:, 0] = C.GENERATORS[1]["cap"]
    avail[:, 1] = C.GENERATORS[2]["cap"]
    avail[:, 2] = pv
    avail[:, 3] = C.GENERATORS[6]["cap"]
    avail[:, 4] = wind
    return avail


@dataclass
class GridDay:
    e_bus: np.ndarray            # (24, 14)
    gen: np.ndarray              # (24, 5) dispatched, MW
    avail: np.ndarray            # (24, 5) available, MW
    flow: np.ndarray             # (24, 20) MW
    curtailed: np.ndarray        # (24, 5) MW
    load: np.ndarray             # (24, 14) MW
    conservation_error: float = 0.0

    @property
    def curtailment_rate(self) -> float:
        ren = np.array([2, 4])          # index of PV and wind in sorted(_GENS)
        avail = self.avail[:, ren].sum()
        curt = self.curtailed[:, ren].sum()
        return float(curt / avail * 100.0) if avail > 0 else 0.0

    @property
    def emissions(self) -> np.ndarray:
        om = np.array([C.GENERATORS[g]["ci"] for g in _GENS])
        return self.gen @ om

    def idc_intensity(self) -> np.ndarray:
        """(24, 5) nodal intensity at the five IDC buses."""
        out = np.zeros((len(C.HOURS), 5))
        for n, bus in C.IDC_BUS.items():
            out[:, n - 1] = self.e_bus[:, bus - 1]
        return out


def run_grid(net: DcNetwork, idc: ModelResult,
             exogenous: np.ndarray) -> GridDay:
    load = bus_demand(idc, exogenous)
    avail = grid_pv_wind_availability()
    e_bus = np.zeros((len(C.HOURS), 14))
    gen = np.zeros_like(avail)
    flow = np.zeros((len(C.HOURS), len(BRANCHES)))
    curt = np.zeros_like(avail)
    worst = 0.0
    for ti, _ in enumerate(C.HOURS):
        res = solve_dc_opf(net, load[ti], avail[ti])
        gen[ti] = res.p_gen
        flow[ti] = res.flow
        curt[ti] = res.curtailed
        e_bus[ti] = nodal_carbon_intensity(res.flow, res.p_gen)
        worst = max(worst, check_carbon_conservation(e_bus[ti], load[ti], res.p_gen))
    return GridDay(e_bus=e_bus, gen=gen, avail=avail, flow=flow,
                   curtailed=curt, load=load, conservation_error=worst)


@dataclass
class TwoStageResult:
    idc: ModelResult
    grid: GridDay
    history: list = field(default_factory=list)
    iterations: int = 0
    converged: bool = False
    damping: float = 1.0
    residual: float = 0.0
    best_iteration: int = 0

    @property
    def carbon_responsibility(self) -> float:
        return float((self.idc.p_grid * self.grid.idc_intensity()).sum())


def run(net: DcNetwork, case: C.CaseSwitch, *, exogenous: np.ndarray,
        x: np.ndarray, y: np.ndarray, pv_avail: np.ndarray,
        verbose: bool = False) -> TwoStageResult:
    """Full two-stage run for one case.

    The fixed point is sought with a damped update

        e_used <- alpha * e_new + (1 - alpha) * e_used

    because the IDC response is a piecewise-linear map: an undamped iteration
    settles into a 2-cycle on this instance (the paper's "monotone carbon under
    feedback" argument does not hold once data relocation is switched on).  The
    damping factor and the achieved residual are reported with the result.
    """
    first = build(x=x, y=y, pv_avail=pv_avail, e_node=None, case=case)
    idc = solve(*first, x=x, y=y, pv_avail=pv_avail, e_node=None, case=case)
    grid = run_grid(net, idc, exogenous)

    if not case.carbon:
        return TwoStageResult(idc=idc, grid=grid, iterations=1, converged=True)

    alpha = C.CV_DAMPING
    e_used = grid.idc_intensity()
    best = None
    history = []
    it = 0
    for it in range(1, C.CV_MAX_ITER + 1):
        m, idx = build(x=x, y=y, pv_avail=pv_avail, e_node=e_used, case=case)
        idc_new = solve(m, idx, x=x, y=y, pv_avail=pv_avail,
                        e_node=e_used, case=case)
        grid_new = run_grid(net, idc_new, exogenous)
        e_new = grid_new.idc_intensity()
        delta = float(np.max(np.abs(e_new - e_used)))
        history.append(dict(iter=it, delta=delta,
                            cost=idc_new.operating_cost,
                            carbon=float((idc_new.p_grid * e_new).sum())))
        if verbose:
            print(f"    iter {it}: delta_e={delta:.3e} "
                  f"cost={idc_new.operating_cost:,.2f} "
                  f"carbon={history[-1]['carbon']:.3f}")
        if best is None or idc_new.operating_cost < best[0]:
            best = (idc_new.operating_cost, idc_new, grid_new, it, delta)
        idc, grid = idc_new, grid_new
        if delta < C.CV_TOL:
            return TwoStageResult(idc=idc, grid=grid, history=history,
                                  iterations=it, converged=True,
                                  damping=alpha, residual=delta)
        e_used = alpha * e_new + (1.0 - alpha) * e_used
    _, idc_b, grid_b, it_b, delta_b = best
    return TwoStageResult(idc=idc_b, grid=grid_b, history=history,
                          iterations=len(history), converged=False,
                          damping=alpha, residual=float(np.mean([h["delta"] for h in history[-5:]])),
                          best_iteration=it_b)
