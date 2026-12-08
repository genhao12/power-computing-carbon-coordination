"""Carbon emission flow (CEF), Eq. (17)-(20).

The paper treats carbon as a virtual flow that follows the active-power flow.
For a node q:

    e_q = ( P_G,q * e_G,q + sum_{p->q} P_{p,q} * rho_{p,q} )
          / ( P_G,q + sum_{p->q} P_{p,q} )                                  (18)

    rho_{p,q} = e_q if P_{p,q} >= 0 else e_p                              (20)

i.e. a branch carries the carbon intensity of its origin node, and the
intensity of a node is the mix of the carbon entering it -- from local
generation (at the unit's own emission factor) and from the incoming branches.

Implemented as one sparse linear system per hour, e = A e + b, which is exact
and handles loops in the flow graph (a Gauss-Seidel sweep would not).
"""

from __future__ import annotations

import numpy as np

from .config import GENERATORS
from .ieee14 import BRANCHES, N_BUS, N_BRANCH

TOL = 1e-9


def nodal_carbon_intensity(dc_flow: np.ndarray, p_gen: np.ndarray,
                           gen_buses=None) -> np.ndarray:
    """Return the node carbon intensity vector e (14,), tCO2/MWh.

    dc_flow : (n_branch,) MW, positive from BRANCHES[k][0] to [1]
    p_gen   : (n_gen,)  MW, in sorted(GENERATORS) bus order
    """
    gens = sorted(GENERATORS)
    if gen_buses is None:
        gen_buses = gens
    omega = np.array([GENERATORS[g]["ci"] for g in gens])

    p_gen_node = np.zeros(N_BUS)
    c_gen_node = np.zeros(N_BUS)
    for i, bus in enumerate(gen_buses):
        p_gen_node[bus - 1] += p_gen[i]
        # a node hosting several units gets the output-weighted factor
        c_gen_node[bus - 1] += p_gen[i] * omega[i]

    inflow = np.zeros(N_BUS)
    A = np.zeros((N_BUS, N_BUS))
    for k, (fb, tb, _, _) in enumerate(BRANCHES):
        f = dc_flow[k]
        if abs(f) <= TOL:
            continue
        if f > 0:
            src, dst = fb - 1, tb - 1
            p = f
        else:
            src, dst = tb - 1, fb - 1
            p = -f
        inflow[dst] += p
        A[dst, src] += p          # e_dst receives p * e_src

    denom = p_gen_node + inflow                       # total entering the node
    b = np.zeros(N_BUS)
    ok = denom > TOL
    for q in range(N_BUS):
        if ok[q]:
            A[q, :] /= denom[q]
            b[q] = c_gen_node[q] / denom[q]
        else:
            A[q, :] = 0.0
    # nodes with no inflow and no generation have zero intensity
    e = np.zeros(N_BUS)
    if ok.any():
        idx = np.where(ok)[0]
        M = np.eye(len(idx)) - A[np.ix_(idx, idx)]
        try:
            e[idx] = np.linalg.solve(M, b[idx])
        except np.linalg.LinAlgError:
            e[idx] = np.linalg.lstsq(M, b[idx], rcond=None)[0]
    return e


def check_carbon_conservation(e: np.ndarray, load_mw: np.ndarray,
                              p_gen: np.ndarray) -> float:
    """Relative closure error of the CEF allocation.

    With a lossless network, the carbon handed to the loads must equal the
    carbon emitted by the generators:  sum_k load_k e_k == sum_g P_g omega_g.
    """
    gens = sorted(GENERATORS)
    omega = np.array([GENERATORS[g]["ci"] for g in gens])
    emitted = float(p_gen @ omega)
    allocated = float(load_mw @ e)
    if emitted <= 0:
        return 0.0
    return abs(allocated - emitted) / emitted
