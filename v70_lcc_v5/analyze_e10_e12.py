# -*- coding: utf-8 -*-
"""Combine E11 shards and summarize E10-E12."""
from __future__ import annotations
import csv, json
from pathlib import Path

ROOT = Path("results/v70_lcc_v5/E10E12")
E8 = Path("results/v70_lcc_v5/E7E9")


def main():
    rows = []
    for p in sorted(ROOT.glob("E11_summary_shard*.csv")):
        rows.extend(list(csv.DictReader(open(p, encoding="utf-8-sig"))))
    with open(ROOT / "E11_summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    stats = {"runs": len(rows)}
    for g in ("A40-H", "B40-H", "A48-H", "B48-H"):
        sub = [r for r in rows if r["group"] == g]
        stats[g] = {
            "runs": len(sub),
            "failed": sum(1 for r in sub if str(r["failed"]).lower() == "true"),
            "accepted": sum(1 for r in sub if str(r["hard_accept"]).lower() == "true"),
            "infeasible": sum(1 for r in sub if "infeasible" in (r.get("reason") or "")),
            "carbon_overrun": sum(1 for r in sub if "carbon_overrun" in (r.get("hard_fail_reason") or "")),
        }
    stats["accepted_total"] = sum(1 for r in rows if str(r["hard_accept"]).lower() == "true")
    (ROOT / "E11_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    # E12 pair with soft
    soft = {r["day"]: r for r in csv.DictReader(open(E8 / "E8_summary.csv", encoding="utf-8-sig"))}
    pairs = []
    for r in rows:
        s = soft.get(r["day"])
        if not s:
            continue
        key = {"A40-H": "A40_curt", "B40-H": "B40_curt",
               "A48-H": "A48_curt", "B48-H": "B48_curt"}[r["group"]]
        pairs.append({"day": r["day"], "group": r["group"],
                      "soft_curt": s.get(key), "hard_curt": r.get("curtailment_mwh"),
                      "soft_emis": s.get(key.replace("_curt", "_emis")),
                      "hard_emis": r.get("emissions_t"),
                      "hard_accept": r.get("hard_accept"),
                      "hard_fail_reason": r.get("hard_fail_reason")})
    with open(ROOT / "E12_summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        if pairs:
            w = csv.DictWriter(fh, fieldnames=list(pairs[0])); w.writeheader(); w.writerows(pairs)
    stats["e12_pairs"] = len(pairs)
    stats["e12_hard_accepted"] = sum(1 for r in pairs if str(r["hard_accept"]).lower() == "true")
    (ROOT / "E12_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
