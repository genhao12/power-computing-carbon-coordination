"""Soft actor-critic (SAC) day-ahead server-capacity provisioning.

Implements Section 5 of Song et al. (2026), Eq. (39)-(57):

* slow-timescale periods h = 1..|T_slow| (six 4-hour blocks here);
* MDP state s_h = predictive statistics of the next fast-timescale block
  (mean / std of workload arrivals per DC and of load / renewable availability
  per MG), Eq. (49)-(50);
* latent Gaussian action a_h mapped through a sigmoid and scaled into
  [S_min, S_max], rounded to integer server counts, Eq. (51);
* reward r_h = -(econ + w_sla * SLA) of the block, Eq. (56);
* soft value / policy / temperature losses, Eq. (53)-(55).

Because the fast-timescale problem is a Gurobi QP, SAC is trained with a
lightweight 4-period block model (``BlockModel``) that reuses the same
equations but drops the DR-CVaR constraints; the trained policy is then
applied to the real 24-hour model.  This is documented in
docs/02_assumptions.md.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

try:
    import gurobipy as gp
    from gurobipy import GRB
    HAVE_GUROBI = True
except Exception:  # pragma: no cover
    gp = None
    GRB = None
    HAVE_GUROBI = False

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    HAVE_TORCH = True
except Exception:  # pragma: no cover
    torch = None
    nn = None
    F = None
    HAVE_TORCH = False

from . import config as C
from .data import _diurnal


# ---------------------------------------------------------------------------
# 4-period deterministic block model used as the SAC environment
# ---------------------------------------------------------------------------
class BlockModel:
    """Deterministic economic dispatch of one slow block with fixed servers."""

    def __init__(self, servers: np.ndarray, ds: dict, t0: int, length: int,
                 carbon: bool = False, temporal: bool = True, spatial: bool = True):
        if not HAVE_GUROBI:
            raise RuntimeError("gurobipy is not available")
        self.T = length
        self.t0 = t0
        self.servers = servers
        self.ds = ds
        self.temporal = temporal
        self.spatial = spatial
        sl = slice(t0, t0 + length)
        self.load = ds["load_nom"][:, sl]
        self.ren = ds["ren_nom"][:, sl]
        self.li = ds["arr_int_nom"][:, sl]
        self.lb = ds["arr_bat_nom"][:, sl]
        self.price_buy = C.BUY_PRICE[sl]
        self.price_sell = C.SELL_PRICE[sl]
        self.mdl = gp.Model("block")
        for k, v in C.GUROBI_PARAMS.items():
            try:
                setattr(self.mdl.Params, k, v)
            except Exception:
                pass
        self.mdl.Params.OutputFlag = 0
        self._build(carbon)

    def _build(self, carbon: bool):
        T, n_mg, n_dc = self.T, len(C.MGS), len(C.DCS)
        self.Pg, self.Pren, self.Pdis, self.Pch = {}, {}, {}, {}
        self.Pbuy, self.Psell, self.Pin, self.Pout, self.SOC = {}, {}, {}, {}, {}
        for m, mg in enumerate(C.MGS):
            for t in range(T):
                self.Pg[m, t] = self.mdl.addVar(0, mg.pgen_max)
                self.Pren[m, t] = self.mdl.addVar(0, float(self.ren[m, t]))
                self.Pdis[m, t] = self.mdl.addVar(0, mg.pdis_max)
                self.Pch[m, t] = self.mdl.addVar(0, mg.pch_max)
                self.Pbuy[m, t] = self.mdl.addVar(0, mg.pbw_max)
                self.Psell[m, t] = self.mdl.addVar(0, mg.psl_max)
                self.Pin[m, t] = self.mdl.addVar(0, mg.pex_max)
                self.Pout[m, t] = self.mdl.addVar(0, mg.pex_max)
                self.SOC[m, t] = self.mdl.addVar(0.1, 0.9)
        self.nu, self.q = {}, {}
        self.wi, self.wb, self.Wp, self.PDC = {}, {}, {}, {}
        W = np.zeros((n_dc, T), dtype=int)
        if self.temporal:
            for d in range(n_dc):
                for t in range(T):
                    W[d, t] = min(C.BATCH_MAX_DELAY, T - 1 - t)
        for d in range(n_dc):
            dests = list(range(n_dc)) if self.spatial else [d]
            for t in range(T):
                for dd in dests:
                    self.nu[d, dd, t] = self.mdl.addVar(0, GRB.INFINITY)
                    for tau in range(t, t + int(W[d, t]) + 1):
                        self.q[d, dd, t, tau] = self.mdl.addVar(0, GRB.INFINITY)
                self.wi[d, t] = self.mdl.addVar(0, GRB.INFINITY)
                self.wb[d, t] = self.mdl.addVar(0, GRB.INFINITY)
                self.Wp[d, t] = self.mdl.addVar(0, GRB.INFINITY)
                self.PDC[d, t] = self.mdl.addVar(0, GRB.INFINITY)

        obj = 0.0
        for m, mg in enumerate(C.MGS):
            dc_of = [d for d, dc in enumerate(C.DCS) if dc.mg == m]
            self.mdl.addConstr(self.SOC[m, 0] == mg.soc0)
            for t in range(1, T):
                self.mdl.addConstr(self.SOC[m, t] * mg.eess == self.SOC[m, t - 1] * mg.eess
                                   + C.DT * (mg.eta_ch * self.Pch[m, t]
                                             - self.Pdis[m, t] / mg.eta_dis))
            for t in range(T):
                self.mdl.addConstr(
                    self.Pg[m, t] + self.Pren[m, t] + self.Pdis[m, t] + self.Pbuy[m, t]
                    + self.Pin[m, t] == float(self.load[m, t]) + self.Pch[m, t]
                    + self.Psell[m, t] + self.Pout[m, t]
                    + gp.quicksum(self.PDC[d, t] for d in dc_of))
                obj += (self.price_buy[t] * self.Pbuy[m, t]
                        - self.price_sell[t] * self.Psell[m, t]) * C.DT
                obj += (mg.gen_a * self.Pg[m, t] * self.Pg[m, t]
                        + mg.gen_b * self.Pg[m, t]) * C.DT
                obj += mg.c_deg * (self.Pch[m, t] + self.Pdis[m, t]) * C.DT
        for t in range(T):
            self.mdl.addConstr(gp.quicksum(self.Pin[m, t] for m in range(n_mg))
                               == gp.quicksum(self.Pout[m, t] for m in range(n_mg)))
        for d, dc in enumerate(C.DCS):
            dests = list(range(n_dc)) if self.spatial else [d]
            for t in range(T):
                self.mdl.addConstr(float(self.li[d, t]) == gp.quicksum(
                    self.nu[d, dd, t] for dd in dests) + self.wi[d, t])
                self.mdl.addConstr(float(self.lb[d, t]) == gp.quicksum(
                    self.q[d, dd, t, tau] for dd in dests
                    for tau in range(t, t + int(max(0, min(C.BATCH_MAX_DELAY, T - 1 - t)))
                                     + 1)) + self.wb[d, t])
                in_nu = gp.quicksum(self.nu[dd, d, t] for dd in dests)
                in_q = gp.quicksum(
                    self.q[dd, d, tau, t] for dd in dests
                    for tau in range(max(0, t - C.BATCH_MAX_DELAY), t + 1)
                    if (dd, d, tau, t) in self.q)
                self.mdl.addConstr(self.Wp[d, t] == in_nu + in_q)
                # capacity must also hold the same-period service reservation that
                # the fast-timescale DR-CVaR constraint requires; a fixed 12 %
                # headroom of the realised arrival is used inside the block model
                head = C.SAC_HEADROOM * (float(self.li[d, t]) + float(self.lb[d, t]))
                self.mdl.addConstr(self.Wp[d, t] + head <= 3600.0 * C.DT * C.SERVER_MU
                                   * float(np.asarray(self.servers[d]).reshape(-1)[self.t0 + t]))
                self.mdl.addConstr(self.PDC[d, t] == dc.pue * (
                    C.SERVER_P_IDLE * float(np.asarray(self.servers[d]).reshape(-1)[self.t0 + t])
                    + C.SERVER_P_PEAK / (3600.0 * C.DT * C.SERVER_MU) * self.Wp[d, t]))
                obj += C.SLA_PENALTY_INT * self.wi[d, t] + C.SLA_PENALTY_BAT * self.wb[d, t]
            for t in range(T):
                for dd in dests:
                    if dd == d:
                        continue
                    vol = C.INTERACTIVE_DATA_MB * self.nu[d, dd, t] / 1000.0
                    for tau in range(t, t + int(max(0, min(C.BATCH_MAX_DELAY,
                                                           T - 1 - t))) + 1):
                        vol += C.BATCH_DATA_MB * self.q[d, dd, t, tau] / 1000.0
                    self.mdl.addConstr(vol <= C.WAN_CAP_GBH[d, dd] * C.DT)
                    obj += C.C_MIG_INT * self.nu[d, dd, t]
                    for tau in range(t, t + int(max(0, min(C.BATCH_MAX_DELAY,
                                                           T - 1 - t))) + 1):
                        obj += C.C_MIG_BAT * self.q[d, dd, t, tau]
        self.mdl.setObjective(obj, GRB.MINIMIZE)
        self.mdl.update()

    def solve_cost(self) -> float:
        self.mdl.optimize()
        if self.mdl.SolCount == 0:
            return 1e9
        return float(self.mdl.ObjVal)


# ---------------------------------------------------------------------------
# MDP / state construction
# ---------------------------------------------------------------------------
STATE_DIM = 2 * len(C.DCS) * 2 + 2 * len(C.MGS) * 2 + C.SLOW_BLOCKS
ACTION_DIM = len(C.DCS)


def block_state(ds: dict, h: int) -> np.ndarray:
    """Predictive statistics of block h (Eq. 49-50), normalised."""
    t0 = h * C.BLOCK_LEN
    sl = slice(t0, t0 + C.BLOCK_LEN)
    s = []
    for d, dc in enumerate(C.DCS):
        mu_i = ds["arr_int_mean"][d, sl].mean() / (C.SERVER_MU_H * dc.s_max)
        sd_i = ds["arr_int_std"][d, sl].mean() / (C.SERVER_MU_H * dc.s_max)
        mu_b = ds["arr_bat_mean"][d, sl].mean() / (C.SERVER_MU_H * dc.s_max)
        sd_b = ds["arr_bat_std"][d, sl].mean() / (C.SERVER_MU_H * dc.s_max)
        s += [mu_i, sd_i, mu_b, sd_b]
    for m, mg in enumerate(C.MGS):
        mu_l = ds["load_mean"][m, sl].mean() / max(mg.load_peak, 1e-9)
        sd_l = ds["load_std"][m, sl].mean() / max(mg.load_peak, 1e-9)
        mu_r = ds["ren_mean"][m, sl].mean() / max(mg.ren_cap, 1e-9)
        sd_r = ds["ren_std"][m, sl].mean() / max(mg.ren_cap, 1e-9)
        s += [mu_l, sd_l, mu_r, sd_r]
    onehot = [0.0] * C.SLOW_BLOCKS
    onehot[h] = 1.0
    return np.asarray(s + onehot, dtype=np.float32)


def decode_servers(a: np.ndarray, beta: float = C.SAC_PHI_MAX) -> np.ndarray:
    """Eq. (51): sigmoid map from latent action to integer server counts."""
    phi = beta * np.tanh(a)
    frac = 1.0 / (1.0 + np.exp(-phi))
    out = []
    for d, dc in enumerate(C.DCS):
        v = dc.s_min + frac[d] * (dc.s_max - dc.s_min)
        out.append(int(round(v)))
    return np.asarray(out, dtype=int)


# ---------------------------------------------------------------------------
# SAC agent
# ---------------------------------------------------------------------------
if HAVE_TORCH:

    class GaussianPolicy(nn.Module):
        def __init__(self, state_dim, action_dim, hidden):
            super().__init__()
            self.fc1 = nn.Linear(state_dim, hidden)
            self.fc2 = nn.Linear(hidden, hidden)
            self.mu = nn.Linear(hidden, action_dim)
            self.log_std = nn.Linear(hidden, action_dim)
            # start from a capacity-safe policy (a ~ +1 -> S close to S_max);
            # SAC then trims capacity where the block has enough slack
            nn.init.constant_(self.mu.bias, 1.2)
            nn.init.constant_(self.log_std.bias, -1.5)

        def forward(self, x):
            h = F.relu(self.fc1(x))
            h = F.relu(self.fc2(h))
            mu = self.mu(h)
            log_std = torch.clamp(self.log_std(h), -20, 2)
            return mu, log_std

        def sample(self, x):
            mu, log_std = self.forward(x)
            std = log_std.exp()
            eps = torch.randn_like(mu)
            u = mu + std * eps
            a = torch.tanh(u)
            logp = (-0.5 * ((u - mu) / std) ** 2 - log_std - 0.5 * np.log(2 * np.pi)).sum(-1, keepdim=True)
            logp -= torch.log(1 - a.pow(2) + 1e-6).sum(-1, keepdim=True)
            return a, logp

        def act(self, state):
            with torch.no_grad():
                mu, _ = self.forward(torch.as_tensor(state, dtype=torch.float32).unsqueeze(0))
                return torch.tanh(mu).squeeze(0).numpy()


    class QNet(nn.Module):
        def __init__(self, state_dim, action_dim, hidden):
            super().__init__()
            self.net = nn.Sequential(
                nn.Linear(state_dim + action_dim, hidden), nn.ReLU(),
                nn.Linear(hidden, hidden), nn.ReLU(),
                nn.Linear(hidden, 1))

        def forward(self, s, a):
            return self.net(torch.cat([s, a], dim=-1))


class SACAgent:
    """Soft actor-critic with automatic temperature tuning (Eq. 53-57)."""

    def __init__(self, state_dim: int = STATE_DIM, action_dim: int = ACTION_DIM,
                 hidden: int = C.SAC_HIDDEN, seed: int = C.SEED_SAC):
        if not HAVE_TORCH:
            raise RuntimeError("torch is not available")
        torch.manual_seed(seed)
        try:  # reproducibility: single-thread CPU kernels, deterministic ops
            torch.set_num_threads(1)
            torch.use_deterministic_algorithms(True)
        except Exception:
            pass
        self.rng = np.random.default_rng(seed)
        self.state_dim, self.action_dim = state_dim, action_dim
        self.policy = GaussianPolicy(state_dim, action_dim, hidden)
        self.q1 = QNet(state_dim, action_dim, hidden)
        self.q2 = QNet(state_dim, action_dim, hidden)
        self.q1_t = QNet(state_dim, action_dim, hidden)
        self.q2_t = QNet(state_dim, action_dim, hidden)
        self.q1_t.load_state_dict(self.q1.state_dict())
        self.q2_t.load_state_dict(self.q2.state_dict())
        self.pi_opt = torch.optim.Adam(self.policy.parameters(), lr=C.SAC_LR)
        self.q_opt = torch.optim.Adam(list(self.q1.parameters()) + list(self.q2.parameters()),
                                      lr=C.SAC_LR)
        self.log_alpha = torch.zeros(1, requires_grad=True)
        self.alpha_opt = torch.optim.Adam([self.log_alpha], lr=C.SAC_ALPHA_LR)
        self.target_entropy = float(C.SAC_TARGET_ENTROPY)
        self.buffer = []
        self.buffer_max = C.SAC_BUFFER

    @property
    def alpha(self):
        return float(self.log_alpha.exp().item())

    def store(self, s, a, r, s2, done):
        self.buffer.append((s, a, r, s2, done))
        if len(self.buffer) > self.buffer_max:
            self.buffer.pop(0)

    def update(self, batch_size: int = C.SAC_BATCH, gamma: float = C.SAC_GAMMA):
        if len(self.buffer) < batch_size:
            return {}
        idx = self.rng.integers(0, len(self.buffer), size=batch_size)
        s = torch.as_tensor(np.stack([self.buffer[i][0] for i in idx]), dtype=torch.float32)
        a = torch.as_tensor(np.stack([self.buffer[i][1] for i in idx]), dtype=torch.float32)
        r = torch.as_tensor(np.array([self.buffer[i][2] for i in idx]), dtype=torch.float32).unsqueeze(-1)
        s2 = torch.as_tensor(np.stack([self.buffer[i][3] for i in idx]), dtype=torch.float32)
        d = torch.as_tensor(np.array([self.buffer[i][4] for i in idx]), dtype=torch.float32).unsqueeze(-1)

        with torch.no_grad():
            a2, logp2 = self.policy.sample(s2)
            q1t = self.q1_t(s2, a2)
            q2t = self.q2_t(s2, a2)
            q_t = torch.min(q1t, q2t) - self.alpha * logp2
            target = r + gamma * (1 - d) * q_t

        q1 = self.q1(s, a)
        q2 = self.q2(s, a)
        q_loss = F.mse_loss(q1, target) + F.mse_loss(q2, target)
        self.q_opt.zero_grad()
        q_loss.backward()
        self.q_opt.step()

        a_pi, logp = self.policy.sample(s)
        q1p = self.q1(s, a_pi)
        q2p = self.q2(s, a_pi)
        q_pi = torch.min(q1p, q2p)
        pi_loss = (self.alpha * logp - q_pi).mean()
        self.pi_opt.zero_grad()
        pi_loss.backward()
        self.pi_opt.step()

        alpha_loss = -(self.log_alpha * (logp.detach() + self.target_entropy)).mean()
        self.alpha_opt.zero_grad()
        alpha_loss.backward()
        self.alpha_opt.step()

        with torch.no_grad():
            for p, tp in zip(self.q1.parameters(), self.q1_t.parameters()):
                tp.data.mul_(1 - C.SAC_TAU_TAR).add_(C.SAC_TAU_TAR * p.data)
            for p, tp in zip(self.q2.parameters(), self.q2_t.parameters()):
                tp.data.mul_(1 - C.SAC_TAU_TAR).add_(C.SAC_TAU_TAR * p.data)
        return dict(q_loss=float(q_loss), pi_loss=float(pi_loss), alpha=self.alpha)


# ---------------------------------------------------------------------------
# training / evaluation
# ---------------------------------------------------------------------------
def reward_block(ds: dict, h: int, servers: np.ndarray, carbon: bool = False) -> float:
    """Negative scalarised block cost (Eq. 56)."""
    srv = {d: np.full(C.HORIZON, int(servers[d])) for d in range(len(C.DCS))}
    bm = BlockModel(srv, ds, h * C.BLOCK_LEN, C.BLOCK_LEN, carbon=carbon)
    cost = bm.solve_cost()
    if cost >= 1e8:
        return -1e4
    return -cost / 500.0


def day_to_ds(day: dict, ref_ds: dict) -> dict:
    """Wrap one simulated day into the ``ds`` dictionary used by the block model.

    The realised day acts as the perfect forecast of the block (``*_nom``) and
    as its predictive mean; the forecast-error levels are taken from the
    training sample so the state keeps a meaningful uncertainty signal.
    """
    ds = {}
    for key in ("load", "ren", "arr_int", "arr_bat"):
        ds[f"{key}_nom"] = day[key]
        ds[f"{key}_mean"] = day[key]
        ds[f"{key}_std"] = ref_ds[f"{key}_std"]
    return ds


def train_sac(days: list[dict], ref_ds: dict, episodes: int = C.SAC_EPISODES,
              seed: int = C.SEED_SAC, verbose: bool = True) -> tuple[SACAgent, list[float]]:
    """Train SAC on simulated days with solver-in-the-loop block rewards."""
    rng = np.random.default_rng(seed)
    agent = SACAgent(seed=seed)
    curve = []
    for ep in range(episodes):
        day = day_to_ds(days[int(rng.integers(len(days)))], ref_ds)
        total = 0.0
        states, actions, rewards = [], [], []
        for h in range(C.SLOW_BLOCKS):
            s = block_state(day, h)
            if ep * C.SLOW_BLOCKS + h < C.SAC_START_STEPS:
                a = rng.uniform(-1, 1, size=ACTION_DIM).astype(np.float32)
            else:
                a = agent.policy.act(s).astype(np.float32)
            servers = decode_servers(a)
            r = reward_block(day, h, servers)
            states.append(s)
            actions.append(a)
            rewards.append(r)
            total += r
        # next-state rewards use the same-day predictive statistics (Eq. 50)
        for h in range(C.SLOW_BLOCKS):
            s2 = block_state(day, min(h + 1, C.SLOW_BLOCKS - 1))
            agent.store(states[h], actions[h], rewards[h], s2, float(h == C.SLOW_BLOCKS - 1))
            agent.update()
        curve.append(total)
        if verbose and (ep + 1) % 50 == 0:
            print(f"  SAC episode {ep + 1:4d}  mean reward (last 50) "
                  f"{np.mean(curve[-50:]):.2f}  alpha={agent.alpha:.3f}")
    return agent, curve


def rollout_policy(agent: SACAgent, ds: dict) -> np.ndarray:
    """Apply the trained policy to the real day: (|D|, |T_slow|) server counts."""
    sched = np.zeros((len(C.DCS), C.SLOW_BLOCKS), dtype=int)
    for h in range(C.SLOW_BLOCKS):
        s = block_state(ds, h)
        a = agent.policy.act(s)
        sched[:, h] = decode_servers(a)
    return sched


def idle_it_energy(servers: dict) -> float:
    total = 0.0
    for d, dc in enumerate(C.DCS):
        total += float(np.sum(C.SERVER_P_IDLE * servers[d]) * C.DT)
    return total
