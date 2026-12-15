"""Exercise local evidence and terminal acceptance without network or optimization."""
import csv
import hashlib
import json

import pytest

from research_team.codex import TeamError
from research_team.evidence import FIELDS, PAPER, snapshot
from research_team.__main__ import smoke_check


@pytest.fixture
def package(tmp_path):
    base = tmp_path / PAPER
    (base / "tables").mkdir(parents=True)
    pair = {
        "group": "main",
        "case": "regular",
        "eligible": "True",
        "input_hash": "identical",
        "batch_executed_mwh": "356.4485",
    }
    with (base / "tables/summary.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for mode, q, e, h in [("S0", 27.44, 1188.75, 0), ("S4", 24.37, 1140.16, 1)]:
            writer.writerow(
                dict(pair, treatment=mode, curtailment_mwh=q, emissions_t=e, p95_start_wait_h=h)
            )
        writer.writerow(dict(pair, case="other", treatment="S0"))
    (base / "tables/power_pairs.csv").write_text(
        "group,case,curtailment_mwh,emissions_t,ramp_ok\nmain,regular,-3.07,-48.59,True\n",
        encoding="utf-8",
    )
    hashes = {
        str(p.relative_to(base)).replace("/", "\\"): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (base / "tables").glob("*.csv")
    }
    (base / "manifest.json").write_text(json.dumps(hashes), encoding="utf-8")
    return tmp_path


def test_summary_scope_and_tampering(package):
    records = snapshot("main/regular", root=package)
    assert len(records["paper_5dc_controlled/tables/summary.csv"]["rows"]) == 2
    with pytest.raises(TeamError, match="缺失"):
        snapshot("main/nosuchcase", root=package)
    (package / PAPER / "tables/summary.csv").write_bytes(b"changed")
    with pytest.raises(TeamError, match="校验"):
        snapshot("main/regular", root=package)


@pytest.mark.parametrize("case", ["../../outside", "main", "main/regular/extra"])
def test_only_named_cases(package, case):
    with pytest.raises(TeamError, match="格式"):
        snapshot(case, root=package)


def test_numerical_acceptance(package):
    records = snapshot("main/regular", root=package)
    delta = {"summary": "弃电 −3.07 MWh，排放 -48.59 t"}
    reports = {
        "experiment": {"summary": "S0 27.44，S4 24.37"},
        "workload": {"summary": "356.4485 MWh，P95 等待 0.0 到 1.0 h"},
        "publication": delta,
        "grid_carbon": delta,
    }
    smoke_check(reports, delta, records)
    with pytest.raises(TeamError, match="数值"):
        smoke_check(reports, {"summary": "3.07 和 -48.59"}, records)
    with pytest.raises(TeamError, match="P95"):
        smoke_check(dict(reports, workload={"summary": "356.4485 MWh，S0、S4 待核"}), delta, records)
    records["paper_5dc_controlled/tables/power_pairs.csv"]["rows"][0]["emissions_t"] = "48.59"
    with pytest.raises(TeamError, match="配对表"):
        smoke_check(reports, delta, records)
