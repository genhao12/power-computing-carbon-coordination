"""Fixed-demand AC feasibility search for the controlled IEEE-14 study.

A solution of the local optimization is only a suggested P and voltage
schedule. The caller must solve an independent forward AC power flow and
check every constraint before accepting any hour.
"""
import numpy as np
from scipy.optimize import minimize


class FixedInjectionAC:
    """Eliminate P and Q by computing the nodal injections of a polar AC state.

    Assumptions match network14: bus 1 is the angle reference, one generator
    per controlled bus, all branches in service, real transformer taps.
    """

    def __init__(self, net, pd, qd, seed, lower, upper):
        self.n = net.nbus
        self.gen = np.asarray(net.gen_idx, int)
        if self.gen[0] != 0 or len(set(self.gen)) != net.ngen or not np.all(net.status):
            raise ValueError("unsupported topology for fixed-injection AC recovery")
        self.pq = np.setdiff1d(np.arange(self.n), self.gen)
        self.base = float(net.base_mva)
        self.demand = (pd + 1j * qd) / self.base
        self.p0 = seed["pg"] / self.base
        self.vm0 = seed["vm"][self.gen]
        self.x0 = np.r_[np.deg2rad(seed["va_deg"][1:]), seed["vm"]]
        self.vmin = net.vmin + 1e-7
        self.vmax = net.vmax - 1e-7
        # Interior margins keep the independent Newton solve away from PV/PQ
        # switching, thermal and ramp tolerances.
        self.lo = (np.r_[lower, net.gen[:, 4]] + 1e-4) / self.base
        self.hi = (np.r_[upper, net.gen[:, 3]] - 1e-4) / self.base
        # Current maps for nodal injections and both sending/receiving ends.
        eye = np.eye(self.n)
        f, t = eye[net.f], eye[net.t]
        y = (1 / (net.r + 1j * net.x))[:, None]
        sh = .5j * net.b[:, None]
        tap = net.tap[:, None]
        yf = ((y + sh) / tap**2) * f - (y / tap) * t
        yt = (y + sh) * t - (y / tap) * f
        self.Y = np.vstack((net.ybus, yf, yt))
        self.bus = np.r_[np.arange(self.n), net.f, net.t]
        self.limit2 = (np.tile(net.rate, 2) / self.base * (1 - 1e-6)) ** 2
        self.eye = eye
        self.last_x = None

    def evaluate(self, x):
        """Return objective, equality and slack vectors with analytical derivatives."""
        if self.last_x is not None and np.array_equal(x, self.last_x):
            return self.last
        magnitude = x[self.n - 1:]
        phase = np.exp(1j * np.r_[0., x[:self.n - 1]])
        v = magnitude * phase
        dv = np.hstack(((1j * v[:, None] * self.eye)[:, 1:], phase[:, None] * self.eye))
        current = self.Y @ v
        s = v[self.bus] * current.conj()
        ds = dv[self.bus] * current.conj()[:, None] + v[self.bus, None] * (self.Y @ dv).conj()
        production = s[:self.n] + self.demand
        self.pg = production[self.gen].real * self.base
        zeq, deq = production[self.pq], ds[self.pq]
        eq = np.r_[zeq.real, zeq.imag]
        jac_eq = np.vstack((deq.real, deq.imag))
        z, dz = production[self.gen], ds[self.gen]
        pq = np.r_[z.real, z.imag]
        dpq = np.vstack((dz.real, dz.imag))
        flows = s[self.n:]
        margin = self.limit2 - abs(flows) ** 2
        dmargin = -2 * (flows.conj()[:, None] * ds[self.n:]).real
        ine = np.r_[pq - self.lo, self.hi - pq, margin]
        jac_ine = np.vstack((dpq, -dpq, dmargin))
        # Minimum squared displacement in per-unit P and generator voltage.
        dp, du = z.real - self.p0, magnitude[self.gen] - self.vm0
        obj = dp @ dp + du @ du
        grad = 2 * dp @ dz.real
        grad[self.n - 1 + self.gen] += 2 * du
        self.last = obj, grad, eq, jac_eq, ine, jac_ine
        self.last_x = x.copy()
        return self.last

    def solve(self):
        if (self.hi < self.lo).any():
            return None
        bounds = [(None, None)] * (self.n - 1) + list(zip(self.vmin, self.vmax))
        start = self.x0.copy()
        start[self.n-1:] = np.clip(start[self.n-1:], self.vmin, self.vmax)
        result = minimize(
            lambda x: self.evaluate(x)[0], start, jac=lambda x: self.evaluate(x)[1],
            method="SLSQP", bounds=bounds,
            constraints=[
                dict(type="eq", fun=lambda x: self.evaluate(x)[2],
                     jac=lambda x: self.evaluate(x)[3]),
                dict(type="ineq", fun=lambda x: self.evaluate(x)[4],
                     jac=lambda x: self.evaluate(x)[5]),
            ],
            options={"maxiter": 100, "ftol": 1e-10},
        )
        # A non-optimal iterate may still be feasible. Final acceptance is by PF.
        _, _, eq, _, ine, _ = self.evaluate(result.x)
        if not np.isfinite(result.x).all() or abs(eq).max() > 1e-7 or ine.min() < -1e-7:
            return None
        return self.pg.copy(), result.x[self.n - 1 + self.gen].copy()
