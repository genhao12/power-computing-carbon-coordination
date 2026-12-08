"""Cross-regional wind / PV complementarity metric, Eq. (21)-(28).

    P^re_t   = (P'^re_t - min) / (max - min)                              (21)
    r_WT = Q_WT/(Q_WT+Q_PV),  r_PV = 1 - r_WT                             (22)
    P^{re,comb}_t = r_WT P^WT_t + r_PV P^PV_t                            (23)
    d_WT = d_PV = eps + (1-eps)(1 - |Q_WT-Q_PV|/max(Q_WT,Q_PV))          (24)-(25)
    dP^WT_{i,j}        = P^WT_j - P^WT_i
    dP^PV_{i,j}        = P^PV_j - P^PV_i
    dP^re_{i,j}        = (P^WT_j - P^WT_i) + (P^PV_j - P^PV_i)
    dP^{re,comb}_{i,j} = r_WT dP^WT_{i,j} + r_PV dP^PV_{i,j}             (26)
    sigma^{WT->PV} = d_WT mean_{i<j} ( 1 - |dP^{re,comb}| /
                          ( r_WT|dP^WT| + r_PV|dP^re| ) )
    sigma^{PV->WT} = d_PV mean_{i<j} ( 1 - |dP^{re,comb}| /
                          ( r_PV|dP^PV| + r_WT|dP^re| ) )                (27)
    sigma^{day} = (sigma^{WT->PV} + sigma^{PV->WT}) / 2                  (28)

**Typesetting correction.**  Eq. (26) is printed as

    dP^WT_{i,j} = P^WT_j - P^PV_i        dP^PV_{i,j} = P^PV_j - P^WT_i
    dP^re_{i,j} = P^WT_j - P^WT_j + P^PV_j - P^PV_j        <- identically 0

The last line can only be a subscript error (the second index of every pair is
``j``, the first should be ``i``).  Reading all three as matched-index
differences is the only interpretation that keeps the bracket of Eq. (27)
inside [0, 1] -- the printed cross terms drive it to -21 -- and it reproduces
the published 0.449 for Case 1 (this implementation: 0.452).  The completely
symmetric variant (denominator r_WT|dP^WT| + r_PV|dP^PV|) is kept as
`variant="symmetric"` for the sensitivity discussion of docs/02_assumptions.md.
"""

from __future__ import annotations

import numpy as np

EPS = 0.8
VARIANTS = ("printed", "symmetric")


def _normalise(p: np.ndarray) -> np.ndarray:
    p = np.asarray(p, dtype=float)
    lo, hi = p.min(), p.max()
    if hi - lo < 1e-12:
        return np.zeros_like(p)
    return (p - lo) / (hi - lo)


def complementarity(p_wt: np.ndarray, p_pv: np.ndarray,
                    q_wt: float, q_pv: float,
                    variant: str = "printed") -> dict:
    """Daily-scale complementarity of one wind / PV pair."""
    if variant not in VARIANTS:
        raise ValueError(variant)
    wt = _normalise(p_wt)
    pv = _normalise(p_pv)
    r_wt = q_wt / (q_wt + q_pv)
    r_pv = 1.0 - r_wt
    d = EPS + (1.0 - EPS) * (1.0 - abs(q_wt - q_pv) / max(q_wt, q_pv))

    T = len(wt)
    i, j = np.triu_indices(T, k=1)
    d_wt = wt[j] - wt[i]
    d_pv = pv[j] - pv[i]
    d_re = d_wt + d_pv
    d_comb = r_wt * d_wt + r_pv * d_pv

    with np.errstate(divide="ignore", invalid="ignore"):
        if variant == "printed":
            s1 = 1.0 - np.abs(d_comb) / (r_wt * np.abs(d_wt) + r_pv * np.abs(d_re))
            s2 = 1.0 - np.abs(d_comb) / (r_pv * np.abs(d_pv) + r_wt * np.abs(d_re))
        else:
            den = r_wt * np.abs(d_wt) + r_pv * np.abs(d_pv)
            s1 = s2 = 1.0 - np.abs(d_comb) / den
    s1 = np.nan_to_num(s1, nan=1.0, posinf=1.0, neginf=1.0)
    s2 = np.nan_to_num(s2, nan=1.0, posinf=1.0, neginf=1.0)

    sigma = (d * s1.mean() + d * s2.mean()) / 2.0
    return dict(sigma=float(sigma), r_wt=r_wt, r_pv=r_pv, d=d,
                sigma_wt_pv=float(d * s1.mean()),
                sigma_pv_wt=float(d * s2.mean()))


def daily_metric(gen: np.ndarray, q_wt: float, q_pv: float,
                 variant: str = "printed") -> dict:
    """`gen` is (24, 5) dispatched output in sorted(GENERATORS) bus order."""
    return complementarity(gen[:, 4], gen[:, 2], q_wt, q_pv, variant=variant)
