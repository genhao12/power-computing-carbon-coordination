# -*- coding: utf-8 -*-
"""Post-run derived-field bookkeeping. Does not change the frozen protocol hash."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import supplement as sup
from .audit_controlled import read_json
from .runner import write_json

OUT = sup.OUT


def main():
    rows = []
    for p in sorted(OUT.glob("**/result.json")):
        r = read_json(p)
        if r.get("status") != "executed":
            continue
        before = dict(r)
        pen = float(r.get("sla_penalty_cny") or 0.0)
        if r.get("total_cost_cny") is not None:
            r["total_cost_incl_sla_cny"] = float(r["total_cost_cny"]) + pen
        if r.get("curtailment_mwh") is not None and r.get("renewable_available_mwh"):
            r["curtailment_rate"] = (float(r["curtailment_mwh"])
                                     / float(r["renewable_available_mwh"]))
        if r.get("emissions_t") and r.get("dc_carbon_responsibility_t") is not None:
            r["dc_share_of_emissions"] = (float(r["dc_carbon_responsibility_t"])
                                          / float(r["emissions_t"]))
        if r.get("batch_executed_mwh"):
            r["emissions_per_batch_mwh"] = (float(r["emissions_t"])
                                            / float(r["batch_executed_mwh"]))
        if r.get("tasks_total"):
            r["on_time_ratio"] = float(r["tasks_on_time"]) / float(r["tasks_total"])
        r["sla_met"] = (str(r.get("sla_status")) == "met")
        if r != before:
            changed = {k: (before.get(k), r.get(k)) for k in r
                       if before.get(k) != r.get(k)}
            write_json(p, r)
            rows.append({"path": str(p.relative_to(OUT)), "changed": json.dumps(
                changed, ensure_ascii=False, default=str)})
    if rows:
        pd.DataFrame(rows).to_csv(OUT / "derived_field_corrections.csv", index=False,
                                  encoding="utf-8-sig")
    write_json(OUT / "bookkeeping_revision.json", {
        "protocol": read_json(OUT / "protocol.json").get("protocol"),
        "change": "recompute derived total_cost_incl_sla_cny/curtailment_rate/etc after verify_day; solver results and authoritative verified metrics unchanged",
        "affected": len(rows),
    })
    print("updated", len(rows), "result files")


if __name__ == "__main__":
    main()
