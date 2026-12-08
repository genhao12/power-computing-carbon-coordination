"""Infeasibility diagnosis: relax every row and every active bound with a
non-negative slack and minimise the total violation, then report which
constraints/bounds have to be violated.
"""
import numpy as np
import scipy.sparse as sp
from scipy.optimize import linprog

from idc_repro import config as C, profiles
from idc_repro.model import build

BIG = 1e9

x, y = profiles.arrivals()
pv = profiles.idc_pv_availability()
case = C.CASES[1]
m, idx = build(x=x, y=y, pv_avail=pv, e_node=None, case=case, cyclic=False)

n = len(m.lb)
rows, cols, vals, labels, hi_l, lo_l = [], [], [], [], [], []
r = 0
for coefs, lo, hi in m.rows:
    for j, v in coefs.items():
        rows.append(r); cols.append(j); vals.append(v)
    labels.append(("row", r, [m.names[j] for j in coefs], lo, hi))
    hi_l.append(hi); lo_l.append(lo)
    r += 1
for j in range(n):
    if np.isfinite(m.ub[j]):
        rows.append(r); cols.append(j); vals.append(1.0)
        labels.append(("ub", r, [m.names[j]], -BIG, m.ub[j]))
        hi_l.append(m.ub[j]); lo_l.append(-BIG); r += 1
    if np.isfinite(m.lb[j]) and m.lb[j] > 0:
        rows.append(r); cols.append(j); vals.append(-1.0)
        labels.append(("lb", r, [m.names[j]], -BIG, -m.lb[j]))
        hi_l.append(-m.lb[j]); lo_l.append(-BIG); r += 1

A = sp.csc_matrix((vals, (rows, cols)), shape=(r, n))
hi_a = np.array([v if np.isfinite(v) else BIG for v in hi_l])
lo_a = np.array([v if np.isfinite(v) else -BIG for v in lo_l])
I = sp.eye(r)
Aub = sp.vstack([sp.hstack([A, -I]), sp.hstack([-A, -I])]).tocsc()
bub = np.concatenate([hi_a, -lo_a])
c = np.zeros(n + r)
c[n:] = 1.0
res = linprog(c, A_ub=Aub, b_ub=bub,
              bounds=[(None, None)] * n + [(0, None)] * r, method="highs")
print("relax status", res.status, "total violation %.5f" % res.fun)
s = res.x[n:]
idx_sorted = np.argsort(-s)
shown = 0
for k in idx_sorted:
    if s[k] < 1e-6 or shown >= 15:
        break
    kind, _, names, lo, hi = labels[k]
    print(f"  {kind:3s} viol={s[k]:.5f} lo={lo:.6g} hi={hi:.6g} {names[:4]}")
    shown += 1
