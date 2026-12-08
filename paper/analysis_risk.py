# -*- coding: utf-8 -*-
"""Tail-risk (VaR/CVaR) metrics for the 50-day v3 batch (v4 risk layer)."""
from pathlib import Path
import json
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARMS = ["fixed_task_same_objective", "no_line_feedback", "linked", "no_carbon_budget"]
rows = []
base = ROOT / "results" / "v70_lcc_v3" / "batch_b"
for arm in ARMS:
    vals = {"curtailment_mwh": [], "emissions_t": [], "total_cost_cny": [],
            "batch_completion_rate": []}
    for d in sorted(base.glob("2023-*")):
        p = d / arm / "metrics.json"
        if not p.exists():
            continue
        m = json.loads(p.read_text(encoding="utf-8")).get("metrics") or {}
        for k in vals:
            if m.get(k) is not None:
                vals[k].append(float(m[k]))
    for k, arr in vals.items():
        if not arr:
            continue
        a = np.asarray(arr, dtype=float)
        q95 = float(np.quantile(a, 0.95))
        tail = a[a >= q95]
        rows.append({"arm": arm, "metric": k, "n": len(a), "mean": float(a.mean()),
                     "median": float(np.median(a)), "p95": q95,
                     "cvar95": float(tail.mean()), "max": float(a.max())})
out = ROOT / "results" / "v70_lcc_v4" / "risk_metrics"
out.mkdir(parents=True, exist_ok=True)
df = pd.DataFrame(rows)
df.to_csv(out / "summary.csv", index=False, encoding="utf-8-sig")
(out / "summary.json").write_text(df.to_json(orient="records", force_ascii=False, indent=2),
                                   encoding="utf-8")
print(df.to_string(index=False))
