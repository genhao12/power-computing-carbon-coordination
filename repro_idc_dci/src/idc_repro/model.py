"""The spatio-temporally coupled energy-data co-optimization model.

Implements Sections 3.1-3.3 and 3.5 of the paper:

    Eq. (1)-(4)    data flow: interactive spatial shift + batch temporal defer
    Eq. (5)-(9)    server power, CPU-utilisation / QoS limits
    Eq. (10)-(14)  EES and ice-storage air-conditioner (ISAC)
    Eq. (15)-(16)  PV (in profiles.py)
    Eq. (29)-(33)  first-stage objective: electricity + maintenance + start/stop
    Eq. (34)-(35)  second-stage objective: + carbon trading at nodal intensity
    Eq. (36)-(38)  power-heat balance, unit / line limits (grid side)

Numerical conventions
---------------------
Data volume is expressed in MATLAB-style "data units" of 1e6 requests per hour
(`config.REQ_PER_UNIT`), which is the scale at which Tab. 2/Fig. A3/Fig. 6 are
mutually consistent.  `srv_per_unit` below converts a data rate into the number
of servers that must be switched on.

Documented deviations (see docs/02_assumptions.md)
--------------------------------------------------
* Eq. (8) is the M/M/1 stability condition; with either candidate service rate
  it is implied by Eq. (7) and is not enforced as a hard row (it would be
  infeasible only through a unit mismatch).
* Eq. (33) telescopes to n_T - n_1, so it cannot produce the 2 279 Yuan of
  Tab. 6.  It is implemented as a start/stop *change* count
  sum_t sum_n |n_{n,t} - n_{n,t-1}|, which is what the cost name implies.
* "X_AC = 0 for t in T_valley" in Eq. (14) contradicts the heat balance
  Eq. (36) whenever the IT load is non-zero in a valley hour; the AC stays
  available in every hour.
* The status binaries of Eq. (11)/(14) are fully determined by the valley
  windows ("charge/ice-make only in valley, discharge/melt only outside"), so
  they are replaced by hour-dependent bounds and the model is solved as an LP.
  `integer_servers=True` restores the integer server count for verification.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import config as C
from .milp import Model

# ---------------------------------------------------------------------------
# design constants the paper leaves open
# ---------------------------------------------------------------------------
P_CHAR_MAX = 0.5          # MW    [X] EES charging limit (C/3 of 1.5 MWh)
P_DISC_MAX = 0.5          # MW    [X]
R_MAKE_MAX = 1.5          # MW_th [X] ice-making rate, one hour to fill the store
R_MELT_MAX = 1.5          # MW_th [X]

# servers that must run per unit of data rate (100 % utilisation)
SRV_PER_UNIT = C.REQ_PER_UNIT / C.LAMBDA_EFF


@dataclass
class ModelResult:
    u_in: np.ndarray
    u_out: np.ndarray
    w_out: np.ndarray
    n_srv: np.ndarray
    z_p: np.ndarray
    p_char: np.ndarray
    p_disc: np.ndarray
    soc_ees: np.ndarray
    r_ac: np.ndarray
    r_make: np.ndarray
    r_melt: np.ndarray
    soc_is: np.ndarray
    p_grid: np.ndarray
    p_pv: np.ndarray
    p_pv_curt: np.ndarray
    p_dc: np.ndarray
    p_ac: np.ndarray

    c_grid: float = 0.0
    c_main_pv: float = 0.0
    c_main_ees: float = 0.0
    c_main_ac: float = 0.0
    c_main_is: float = 0.0
    c_startstop: float = 0.0
    c_carbon: float = 0.0

    objective: float = 0.0
    status: str = ""
    runtime: float = 0.0

    @property
    def c_main(self) -> float:
        return self.c_main_pv + self.c_main_ees + self.c_main_ac + self.c_main_is

    @property
    def operating_cost(self) -> float:
        """The quantity of Tab. 6: purchase + maintenance + start/stop + carbon."""
        return self.c_grid + self.c_main + self.c_startstop + self.c_carbon


def build(*, x: np.ndarray, y: np.ndarray, pv_avail: np.ndarray,
          e_node: np.ndarray | None, case: C.CaseSwitch,
          cyclic: bool | None = None,
          integer_servers: bool = False) -> tuple[Model, dict]:
    """Assemble the model.

    x, y      : (24, 5) arrivals of interactive / batch requests, data units
    pv_avail  : (24, 5) behind-the-meter PV availability, MW
    e_node    : (24, 5) nodal carbon intensity at the IDC buses, tCO2/MWh,
                or None for the first stage and the non-carbon-aware cases
    """
    cyclic = C.CYCLIC_STORAGE if cyclic is None else cyclic
    hours = _hours()
    n_idc = 5
    m = Model()
    I: dict[str, np.ndarray] = {}

    def plane(prefix: str, lb: float = 0.0, ub: float = np.inf,
              integer: bool = False) -> np.ndarray:
        arr = np.zeros((len(hours), n_idc), dtype=int)
        for ti, t in enumerate(hours):
            for ni, n in enumerate(range(1, n_idc + 1)):
                arr[ti, ni] = m.var(f"{prefix}[{n},{t}]", lb=lb, ub=ub,
                                    integer=integer)
        return arr

    I["u_in"] = plane("u_in")
    I["u_out"] = plane("u_out")
    I["n_srv"] = plane("n_srv", ub=C.N_SERVERS, integer=integer_servers)
    I["z_p"] = plane("z_p")
    # the valley windows make the status binaries of Eq. (11)/(14) redundant,
    # so the forbidden directions are closed by bounds instead
    I["p_char"] = np.zeros((len(hours), n_idc), dtype=int)
    I["p_disc"] = np.zeros_like(I["p_char"])
    I["r_make"] = np.zeros_like(I["p_char"])
    I["r_melt"] = np.zeros_like(I["p_char"])
    for ti, t in enumerate(hours):
        valley = t in C.VALLEY_HOURS
        for ni, n in enumerate(range(1, n_idc + 1)):
            I["p_char"][ti, ni] = m.var(
                f"p_char[{n},{t}]", ub=P_CHAR_MAX if valley else 0.0)
            I["p_disc"][ti, ni] = m.var(
                f"p_disc[{n},{t}]", ub=0.0 if valley else P_DISC_MAX)
            I["r_make"][ti, ni] = m.var(
                f"r_make[{n},{t}]", ub=R_MAKE_MAX if (valley and case.cooling) else 0.0)
            I["r_melt"][ti, ni] = m.var(
                f"r_melt[{n},{t}]", ub=R_MELT_MAX if (not valley and case.cooling) else 0.0)
    I["soc_ees"] = plane("soc_ees", lb=C.EES_SOC_MIN, ub=C.EES_SOC_MAX)
    I["r_ac"] = plane("r_ac", ub=C.AC_CAP * C.AC_COP)
    I["soc_is"] = plane("soc_is", lb=C.IS_SOC_MIN, ub=C.IS_SOC_MAX)
    I["p_grid"] = plane("p_grid", ub=C.P_GRID_MAX_MW)
    I["p_pv_curt"] = plane("p_pv_curt", ub=C.Q_PV)

    # ---------------- objective: electricity + maintenance ---------------
    for ti, t in enumerate(hours):
        price = C.tou_price(t) * 1000.0          # Yuan/kWh -> Yuan/MWh
        for ni in range(n_idc):
            m.cost[I["p_grid"][ti, ni]] += price
            m.cost[I["p_char"][ti, ni]] += C.C_EES_MAINT * C.EES_EFF
            m.cost[I["p_disc"][ti, ni]] += C.C_EES_MAINT / C.EES_EFF
            m.cost[I["r_ac"][ti, ni]] += C.C_AC_MAINT
            m.cost[I["r_make"][ti, ni]] += C.C_AC_MAINT + C.C_IS_MAINT * C.IS_MAKING_EFF
            m.cost[I["r_melt"][ti, ni]] += C.C_IS_MAINT / C.IS_MELTING_EFF
            # Eq. (32), PV part.  p_pv_avail is a constant, so a cost of
            # -C_PV_MAINT on the *curtailed* PV is the same as C_PV_MAINT on the
            # PV actually used.  Without it PV is free at the margin and the LP
            # inflates the server count whenever PV would otherwise be spilled.
            m.cost[I["p_pv_curt"][ti, ni]] -= C.C_PV_MAINT
            # negligible data-movement penalty (C.TRANSFER_PENALTY Yuan per data
            # unit).  Without it the fleet-wide interactive balance of Eq. (2)
            # leaves the *allocation* of data between IDCs completely free
            # whenever the cost is flat, so the reported carbon responsibility
            # of the non-carbon-aware cases depends on LP tie-breaking.
            m.cost[I["u_out"][ti, ni]] += C.TRANSFER_PENALTY

    # ---------------- data flow ------------------------------------------
    # Batch data deferred at hour t is delivered at exactly one later hour
    # t+lag, lag = 1..Tdelay.  Eq. (1) of the paper writes the recovered amount
    # as sum_{td in Tdelay} w_out[t-td] with w_in = y[t] - w_out[t], which adds
    # the *same* w_out chunk at t+1 AND at t+2 and therefore processes ~1 % more
    # data than arrives (violating Eq. (2)/(4)).  Splitting the deferral by its
    # delivery lag, defer[t, lag], removes the double count:
    #     z_p[t] = u_in[t] + y[t] - sum_lag defer[t, lag] + sum_lag defer[t-lag, lag]
    # so that sum_t z_p = sum_t u_in + sum_t y exactly.
    n_lag = max(int(C.BATCH_DELAY_MAX), 1) if C.BATCH_DELAY_MAX > 0 else 0
    I["defer"] = {}
    if n_lag:
        for lag in range(1, n_lag + 1):
            arr = np.zeros((len(hours), n_idc), dtype=int)
            for ti in range(len(hours)):
                for ni in range(n_idc):
                    ub = float(y[ti, ni]) if ti + lag < len(hours) else 0.0
                    arr[ti, ni] = m.var(f"defer[{ni+1},{hours[ti]},{lag}]",
                                        ub=ub)
                    m.cost[arr[ti, ni]] += C.TRANSFER_PENALTY
            I["defer"][lag] = arr

    for ti, t in enumerate(hours):
        for ni in range(n_idc):
            u_in, u_out, zp = I["u_in"][ti, ni], I["u_out"][ti, ni], I["z_p"][ti, ni]
            coefs = {zp: 1.0, u_in: -1.0}
            for lag in range(1, n_lag + 1):
                coefs[I["defer"][lag][ti, ni]] = 1.0
                if ti - lag >= 0:
                    coefs[I["defer"][lag][ti - lag, ni]] = -1.0
            m.add_eq(coefs, float(y[ti, ni]))
            # you cannot defer more batch data than actually arrived in that hour
            cap = {I["defer"][lag][ti, ni]: 1.0
                   for lag in range(1, n_lag + 1) if ti + lag < len(hours)}
            if cap:
                m.add_le(cap, float(y[ti, ni]))
            # CPU utilisation, Eq. (7)
            m.add_le({zp: SRV_PER_UNIT / C.U_MAX, I["n_srv"][ti, ni]: -1.0}, 0.0)
            if not case.data:
                m.add_eq({u_out: 1.0}, 0.0)
                m.add_eq({u_in: 1.0}, float(x[ti, ni]))
                for lag in range(1, n_lag + 1):
                    if ti + lag < len(hours):
                        m.add_eq({I["defer"][lag][ti, ni]: 1.0}, 0.0)
        if case.data:
            # interactive data is conserved across the IDC fleet, Eq. (2)
            m.add_eq({I["u_in"][ti, ni]: 1.0 for ni in range(n_idc)},
                     float(x[ti].sum()))
            for ni in range(n_idc):
                m.add_ge({I["u_out"][ti, ni]: 1.0, I["u_in"][ti, ni]: 1.0},
                         float(x[ti, ni]))
        if t == hours[-1]:
            for ni in range(n_idc):
                m.add_eq({I["u_out"][ti, ni]: 1.0}, 0.0)          # Eq. (3)
    # Eq. (3): no batch data may leave the horizon.  Enforced through the
    # upper bound of every defer[t, lag] (zero when t + lag >= T).

    # ---------------- energy flow ----------------------------------------
    for ti, t in enumerate(hours):
        valley = t in C.VALLEY_HOURS
        for ni in range(n_idc):
            n_srv, zp = I["n_srv"][ti, ni], I["z_p"][ti, ni]
            p_dyn_c = (C.P_PEAK_MW - C.P_IDLE_MW) * SRV_PER_UNIT
            heat_c = p_dyn_c * C.IT_HEAT_EFF
            r_ac, r_make, r_melt = (I["r_ac"][ti, ni], I["r_make"][ti, ni],
                                    I["r_melt"][ti, ni])
            # heat balance, Eq. (36)
            m.add_eq({zp: heat_c, n_srv: C.P_IDLE_MW * C.IT_HEAT_EFF,
                      r_ac: -1.0, r_melt: -1.0}, 0.0)
            # electrical balance, Eq. (36)
            m.add_eq({
                zp: p_dyn_c, n_srv: C.P_IDLE_MW,
                I["p_char"][ti, ni]: 1.0, I["p_disc"][ti, ni]: -1.0,
                r_ac: 1.0 / C.AC_COP, r_make: 1.0 / C.AC_COP,
                I["p_grid"][ti, ni]: -1.0, I["p_pv_curt"][ti, ni]: 1.0,
            }, float(pv_avail[ti, ni]))

            # --- EES, Eq. (10)-(11)
            coefs = {I["soc_ees"][ti, ni]: 1.0,
                     I["p_char"][ti, ni]: -C.EES_EFF,
                     I["p_disc"][ti, ni]: 1.0 / C.EES_EFF}
            if ti > 0:
                coefs[I["soc_ees"][ti - 1, ni]] = -1.0
                m.add_eq(coefs, 0.0)
            else:
                m.add_eq(coefs, C.EES_SOC_INIT)
            if ti == len(hours) - 1 and cyclic:
                m.add_eq({I["soc_ees"][ti, ni]: 1.0}, C.EES_SOC_INIT)

            # --- ice storage, Eq. (12)-(14)
            if case.cooling:
                coefs = {I["soc_is"][ti, ni]: 1.0,
                         I["r_make"][ti, ni]: -C.IS_MAKING_EFF,
                         I["r_melt"][ti, ni]: 1.0 / C.IS_MELTING_EFF}
                if ti > 0:
                    coefs[I["soc_is"][ti - 1, ni]] = -(1.0 - C.IS_LOSS)
                    m.add_eq(coefs, 0.0)
                else:
                    m.add_eq(coefs, C.IS_SOC_INIT)
                if ti == len(hours) - 1 and cyclic:
                    m.add_eq({I["soc_is"][ti, ni]: 1.0}, C.IS_SOC_INIT)
            else:
                m.add_eq({I["soc_is"][ti, ni]: 1.0}, C.IS_SOC_INIT)
            # AC compressor rating shared by direct cooling and ice making
            m.add_le({r_ac: 1.0, r_make: 1.0}, C.AC_CAP * C.AC_COP)

    # ---------------- start/stop cost, Eq. (33) ---------------------------
    for ni in range(n_idc):
        for ti in range(1, len(hours)):
            j = m.var(f"ss[{ni},{hours[ti]}]")
            m.cost[j] = C.CS_START_STOP
            m.add_ge({j: 1.0, I["n_srv"][ti, ni]: -1.0,
                      I["n_srv"][ti - 1, ni]: 1.0}, 0.0)
            m.add_ge({j: 1.0, I["n_srv"][ti, ni]: 1.0,
                      I["n_srv"][ti - 1, ni]: -1.0}, 0.0)

    # ---------------- carbon trading, Eq. (35) ---------------------------
    if case.carbon and e_node is not None:
        for ti, t in enumerate(hours):
            for ni in range(n_idc):
                m.cost[I["p_grid"][ti, ni]] += C.CARBON_PRICE * float(e_node[ti, ni])
    return m, I


def _hours():
    return C.HOURS


def solve(m: Model, idx: dict, *, x, y, pv_avail, e_node, case,
          time_limit: float = 900.0) -> ModelResult:
    import time
    t0 = time.perf_counter()
    res = m.solve(time_limit=time_limit)
    elapsed = time.perf_counter() - t0
    if res.x is None:
        raise RuntimeError(f"IDC model failed: {res.message}")
    v = res.x
    srv = C.REQ_PER_UNIT / C.LAMBDA_EFF
    out = ModelResult(
        u_in=v[idx["u_in"]], u_out=v[idx["u_out"]],
        w_out=sum(v[idx["defer"][lag]] for lag in sorted(idx["defer"]))
        if idx["defer"] else np.zeros_like(v[idx["u_in"]]),
        n_srv=v[idx["n_srv"]], z_p=v[idx["z_p"]],
        p_char=v[idx["p_char"]], p_disc=v[idx["p_disc"]],
        soc_ees=v[idx["soc_ees"]],
        r_ac=v[idx["r_ac"]], r_make=v[idx["r_make"]], r_melt=v[idx["r_melt"]],
        soc_is=v[idx["soc_is"]],
        p_grid=v[idx["p_grid"]], p_pv=pv_avail, p_pv_curt=v[idx["p_pv_curt"]],
        p_dc=(C.P_PEAK_MW - C.P_IDLE_MW) * srv * v[idx["z_p"]]
             + C.P_IDLE_MW * v[idx["n_srv"]],
        p_ac=(v[idx["r_ac"]] + v[idx["r_make"]]) / C.AC_COP,
        status=str(res.status), objective=float(res.fun), runtime=elapsed,
    )
    price = np.array([C.tou_price(t) * 1000.0 for t in _hours()])[:, None]
    out.c_grid = float((price * out.p_grid).sum())
    out.c_main_pv = float(C.C_PV_MAINT * (pv_avail - out.p_pv_curt).sum())
    out.c_main_ees = float(C.C_EES_MAINT *
                           (C.EES_EFF * out.p_char + out.p_disc / C.EES_EFF).sum())
    out.c_main_ac = float(C.C_AC_MAINT * (out.r_ac + out.r_make).sum())
    out.c_main_is = float(C.C_IS_MAINT *
                          (C.IS_MAKING_EFF * out.r_make
                           + out.r_melt / C.IS_MELTING_EFF).sum())
    out.c_startstop = float(C.CS_START_STOP *
                            np.abs(np.diff(out.n_srv, axis=0)).sum())
    if e_node is not None:
        out.c_carbon = float(C.CARBON_PRICE * (out.p_grid * e_node).sum())
    return out
