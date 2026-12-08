# -*- coding: utf-8 -*-
"""WGAN-GP scenario generator for renewable/load uncertainty (v4).

Trains a small Wasserstein GAN with gradient penalty on 24 h profiles derived
from 2022-2023 ERA5/Open-Meteo data at the five design-document coordinates.
The generated scenarios are an uncertainty representation, not a claim that the
GAN reproduces raw CDS ERA5.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from .data_io.era5 import COORDS, _hourly, fetch_point

CHANNELS = ["wind_mps", "ghi_system_kw_m2", "ghi_idc_kw_m2", "temp_c"]


def _load_days(cache_dir, years=("2022", "2023")):
    raws = {k: fetch_point(lat, lon, "2022-01-01", "2023-12-31", cache_dir)
            for k, (lat, lon) in COORDS.items()}
    days = []
    for year in years:
        for date in _dates(year):
            try:
                w = _hourly(raws["wind_system"], "wind_speed_100m", date)
                g = _hourly(raws["pv_system"], "shortwave_radiation", date) / 1000.0
                t = _hourly(raws["pv_system"], "temperature_2m", date)
                idc = np.mean([_hourly(raws[k], "shortwave_radiation", date) for k in
                               ("pv_idc1", "pv_idc2", "pv_idc3")], axis=0) / 1000.0
                if min(len(w), len(g), len(t), len(idc)) != 24:
                    continue
                days.append(np.stack([w, g, idc, t], axis=0))
            except Exception:
                continue
    return np.asarray(days, dtype=np.float32)


def _dates(year):
    import pandas as pd
    return pd.date_range("%s-01-01" % year, "%s-12-31" % year).strftime("%Y-%m-%d")


class Generator(nn.Module):
    def __init__(self, latent=32, out_dim=96):
        super().__init__()
        self.fc = nn.Linear(latent, 32 * 6)
        self.net = nn.Sequential(
            nn.ConvTranspose1d(32, 64, kernel_size=4, stride=2, padding=1),
            nn.ReLU(),
            nn.ConvTranspose1d(64, 32, kernel_size=4, stride=2, padding=1),
            nn.ReLU(),
            nn.Conv1d(32, 4, kernel_size=3, padding=1),
            nn.Tanh(),
        )

    def forward(self, z):
        x = self.fc(z).reshape(len(z), 32, 6)
        return self.net(x).reshape(len(z), -1)


class Critic(nn.Module):
    def __init__(self, in_dim=96):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv1d(4, 32, kernel_size=3, padding=1), nn.LeakyReLU(0.2),
            nn.Conv1d(32, 64, kernel_size=3, padding=1), nn.LeakyReLU(0.2),
            nn.Flatten(),
            nn.Linear(64 * 24, 128), nn.LeakyReLU(0.2),
            nn.Linear(128, 1),
        )

    def forward(self, x):
        return self.net(x.reshape(len(x), 4, 24))


def train_gan(days, epochs=600, batch=32, latent=32, lr=1e-4, device=None,
              seed=20261207):
    torch.manual_seed(seed)
    np.random.seed(seed)
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    x = torch.tensor(days.reshape(len(days), -1))
    # per-channel min/max normalisation to [-1, 1]
    lo = x.min(dim=0).values
    hi = x.max(dim=0).values
    x = 2 * (x - lo) / (hi - lo + 1e-8) - 1
    x = x.to(device)
    G, D = Generator(latent).to(device), Critic().to(device)
    og, od = torch.optim.Adam(G.parameters(), lr=lr, betas=(0.5, 0.9)), \
             torch.optim.Adam(D.parameters(), lr=lr, betas=(0.5, 0.9))
    n = len(x)
    history = []
    for ep in range(epochs):
        perm = torch.randperm(n)
        for i in range(0, n, batch):
            real = x[perm[i:i + batch]]
            if len(real) < 2:
                continue
            z = torch.randn(len(real), latent, device=device)
            fake = G(z)
            # critic
            od.zero_grad()
            d_real = D(real).mean()
            d_fake = D(fake.detach()).mean()
            eps = torch.rand(len(real), 1, device=device)
            mixed = eps * real + (1 - eps) * fake.detach()
            mixed.requires_grad_(True)
            score = D(mixed)
            grad = torch.autograd.grad(score.sum(), mixed, create_graph=True)[0]
            gp = ((grad.norm(2, dim=1) - 1) ** 2).mean()
            loss_d = d_fake - d_real + 10.0 * gp
            loss_d.backward()
            od.step()
            # generator
            og.zero_grad()
            z = torch.randn(len(real), latent, device=device)
            loss_g = -D(G(z)).mean()
            loss_g.backward()
            og.step()
        history.append({"epoch": ep + 1,
                        "loss_d": float(loss_d.detach()), "loss_g": float(loss_g.detach())})
    return G, lo.cpu().numpy(), hi.cpu().numpy(), history


def generate(G, lo, hi, n=500, latent=32, device=None):
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    G.eval()
    with torch.no_grad():
        z = torch.randn(n, latent, device=device)
        x = G(z).cpu().numpy()
    x = (x + 1) / 2 * (hi - lo + 1e-8) + lo
    return x.reshape(n, len(CHANNELS), 24)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="data_raw/era5")
    ap.add_argument("--out", default="data_processed/wgan_scenarios_v4.npz")
    ap.add_argument("--epochs", type=int, default=600)
    ap.add_argument("--n", type=int, default=500)
    args = ap.parse_args(argv)
    days = _load_days(args.cache)
    if len(days) < 100:
        raise RuntimeError("not enough daily profiles: %d" % len(days))
    print("days", days.shape)
    G, lo, hi, hist = train_gan(days, epochs=args.epochs)
    scen = generate(G, lo, hi, n=args.n)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out, scenarios=scen, channels=np.array(CHANNELS),
             empirical=days, lo=lo, hi=hi)
    stats = {
        "n_train_days": int(len(days)), "n_scenarios": int(len(scen)),
        "channels": CHANNELS, "epochs": args.epochs,
        "empirical_mean": days.mean(axis=(0, 2)).round(4).tolist(),
        "scenario_mean": scen.mean(axis=(0, 2)).round(4).tolist(),
        "empirical_std": days.std(axis=(0, 2)).round(4).tolist(),
        "scenario_std": scen.std(axis=(0, 2)).round(4).tolist(),
        "last_history": hist[-5:],
    }
    (out.with_suffix(".json")).write_text(json.dumps(stats, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
