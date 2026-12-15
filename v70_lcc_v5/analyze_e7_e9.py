# -*- coding: utf-8 -*-
"""Combine/analyze E8 shards; write 50-day paired table and summary."""
from __future__ import annotations
import csv, glob, json, statistics
from pathlib import Path

ROOT = Path("results/v70_lcc_v5")
E3 = ROOT / "E3_50days"
E8 = ROOT / "E7E9" / "E8"
OUT = ROOT / "E7E9"


def read_metrics(p):
    try:
        x = json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None
    return x.get("metrics") or None


def main():
    rows = []
    for d in sorted(E8.glob("2023-*")):
        date = d.name
        a40 = read_metrics(E3 / date / "A_fixed_task" / "metrics.json")
        b40 = read_metrics(E3 / date / "B_flexible_locked_schedule" / "metrics.json")
        a48 = read_metrics(d / "A48_fixed" / "metrics.json")
        b48 = read_metrics(d / "B48_flexible" / "metrics.json")
        if not all((a40, b40, a48, b48)):
            continue
        row = {"day": date}
        for k, m in (("A40", a40), ("B40", b40), ("A48", a48), ("B48", b48)):
            row[k + "_curt"] = m.get("curtailment_mwh")
            row[k + "_emis"] = m.get("emissions_t")
            row[k + "_comp"] = m.get("batch_completion_rate")
            row[k + "_cap"] = m.get("carbon_cap_status")
        row["B40_minus_A40"] = row["B40_curt"] - row["A40_curt"]
        row["B48_minus_A48"] = row["B48_curt"] - row["A48_curt"]
        row["A48_minus_A40"] = row["A48_curt"] - row["A40_curt"]
        row["B48_minus_B40"] = row["B48_curt"] - row["B40_curt"]
        row["flex_effect_improved"] = row["B48_minus_A48"] < row["B40_minus_A40"]
        rows.append(row)
    if rows:
        cols = list(rows[0])
        with open(OUT / "E8_summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
    def mean(k):
        vals = [r[k] for r in rows if r.get(k) is not None]
        return statistics.mean(vals) if vals else None
    stats = {"n_days": len(rows)}
    for k in ("A40_curt", "B40_curt", "A48_curt", "B48_curt",
              "B40_minus_A40", "B48_minus_A48", "A48_minus_A40", "B48_minus_B40",
              "A40_emis", "B40_emis", "A48_emis", "B48_emis"):
        stats["mean_" + k] = mean(k)
    stats["days_flex_effect_improved"] = sum(1 for r in rows if r["flex_effect_improved"])
    stats["days_B48_minus_A48_negative"] = sum(1 for r in rows if r["B48_minus_A48"] < 0)
    stats["days_B40_minus_A40_negative"] = sum(1 for r in rows if r["B40_minus_A40"] < 0)
    (OUT / "E8_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
