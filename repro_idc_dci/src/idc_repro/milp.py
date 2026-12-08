"""A very small MILP builder on top of scipy.optimize.milp (HiGHS).

The paper's model only needs bounded variables, linear equalities / inequalities
and binary or integer flags, so a full algebraic modelling language would be
dead weight.  This helper keeps the model code declarative while leaving the
numerical work to HiGHS.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, milp

INF = np.inf


class Model:
    def __init__(self) -> None:
        self.lb: list[float] = []
        self.ub: list[float] = []
        self.integrality: list[int] = []
        self.cost: list[float] = []
        self.names: list[str] = []
        self.rows: list[tuple[dict, float, float]] = []   # (coefs, lo, hi)
        self._index: dict[str, int] = {}

    # -- variables ---------------------------------------------------------
    def var(self, name: str, lb: float = 0.0, ub: float = INF,
            integer: bool = False, cost: float = 0.0) -> int:
        if name in self._index:
            raise KeyError(f"duplicate variable {name}")
        i = len(self.lb)
        self._index[name] = i
        self.lb.append(lb)
        self.ub.append(ub)
        self.integrality.append(1 if integer else 0)
        self.cost.append(cost)
        self.names.append(name)
        return i

    def __getitem__(self, name: str) -> int:
        return self._index[name]

    # -- constraints -------------------------------------------------------
    def add(self, coefs: dict, lo: float = -INF, hi: float = INF,
            name: str = "") -> None:
        if not coefs:
            raise ValueError("empty constraint")
        self.rows.append((coefs, lo, hi))

    def add_eq(self, coefs: dict, rhs: float) -> None:
        self.add(coefs, rhs, rhs)

    def add_le(self, coefs: dict, rhs: float) -> None:
        self.add(coefs, -INF, rhs)

    def add_ge(self, coefs: dict, rhs: float) -> None:
        self.add(coefs, rhs, INF)

    # -- solve -------------------------------------------------------------
    def solve(self, time_limit: float = 600.0, mip_gap: float = 1e-6):
        n = len(self.lb)
        if not self.rows:
            raise RuntimeError("no constraints")
        rows, cols, vals = [], [], []
        blo = np.empty(len(self.rows))
        bhi = np.empty(len(self.rows))
        for r, (coefs, lo, hi) in enumerate(self.rows):
            for j, v in coefs.items():
                rows.append(r)
                cols.append(j)
                vals.append(v)
            blo[r] = lo
            bhi[r] = hi
        A = sp.csc_matrix((vals, (rows, cols)), shape=(len(self.rows), n))
        res = milp(
            c=np.asarray(self.cost, dtype=float),
            constraints=LinearConstraint(A, blo, bhi),
            integrality=np.asarray(self.integrality, dtype=int),
            bounds=Bounds(np.asarray(self.lb, dtype=float),
                          np.asarray(self.ub, dtype=float)),
            options=dict(time_limit=time_limit, mip_rel_gap=mip_gap, disp=False),
        )
        return res

    def result_dict(self, x: np.ndarray) -> dict:
        return {name: float(x[i]) for i, name in enumerate(self.names)}


@dataclass
class SolveReport:
    status: str
    objective: float
    runtime: float = 0.0
    mip_gap: float = 0.0
    extra: dict = field(default_factory=dict)
