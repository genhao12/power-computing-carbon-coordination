"""Regression checks for the public-job scale and the pre-P/Q audit."""
from types import SimpleNamespace

import numpy as np
import pytest

from v70_lcc_v4.audit_controlled import (
    candidate_pairs, check_public_input, job_delivery, read_csv,
)
from v70_lcc_v4.controlled import PUBLIC_TASKS, experiment_matrix
from v70_lcc_v4.temporal_match import maximize_overlap


def test_sub_wh_job_is_not_complete_if_never_executed():
    work = 7.083333333333e-8
    task = SimpleNamespace(arrival=0, deadline=1, energy_mwh=work)
    item = dict(arrival="0", deadline="1", energy_mwh=str(work),
                on_time="False", executed_mwh="0")
    assert not job_delivery(task, item, np.zeros(2))
    with pytest.raises(ValueError, match="completion"):
        job_delivery(task, dict(item, on_time="True"), np.zeros(2))
    complete = dict(item, on_time="True", executed_mwh=str(work))
    assert job_delivery(task, complete, np.array([work, 0]))
    with pytest.raises(ValueError, match="fixed time"):
        job_delivery(task, complete, np.array([work, 0]), np.array([0, work]))


def test_public_input_checks_each_job_against_watts():
    source = read_csv(PUBLIC_TASKS)
    case = SimpleNamespace(name="p80_k0.5", scale=.5)
    inputs = dict(tasks=[dict(task_id=r["task_id"], energy_mwh=.5 * float(r["energy_mwh"]))
                         for r in source])
    result = check_public_input("scale", case, inputs, source)
    assert result["jobs"] == 30
    assert result["input_mwh"] == pytest.approx(.017699958569444, abs=1e-13)
    inputs["tasks"][0]["energy_mwh"] *= 1000
    with pytest.raises(ValueError, match="GPU hours"):
        check_public_input("scale", case, inputs, source)


def test_pair_census_keeps_missing_baselines_and_failed_solutions():
    rows = [dict(group=g, case=c.name, treatment=k, input_hash=c.name,
                 status="executed", eligible=True)
            for g, c, arms in experiment_matrix() for k in arms]
    assert len(rows) == 562
    for row in rows:
        if row["case"] == "d1_s0":
            row.update(status="no_fixed_reference", eligible=False)
        if row["case"] == "regular" and row["treatment"] == "S4":
            row.update(status="day_ahead_failed", eligible=False)
        if row["case"] == "congested" and row["treatment"] == "S4":
            row["eligible"] = False
    pairs = {r["case"]: r for r in candidate_pairs(rows)}
    assert len(pairs) == 149
    assert pairs["d1_s0"]["condition"] == "no_fixed_reference"
    assert pairs["regular"]["condition"] == "day_ahead_failed"
    assert pairs["congested"]["condition"] == "candidate_ineligible"
    assert pairs["p80_l80"]["condition"] == "candidate_pair"


def test_overlap_conserves_sub_wh_job_and_returns_mwh():
    work = 7.083333333333e-8
    inputs = dict(slots=2, sites=[dict(p_load_kw_per_server=1)],
                  capacity=[[1000, 1000]], interactive=[[0, 0]], profile={"x": [work, 0]},
                  tasks=[dict(task_id="x", origin_site=0, arrival=0, deadline=1,
                              energy_mwh=work)])
    result, trace = maximize_overlap(inputs, [0, work])
    assert result == pytest.approx(work, abs=1e-14)
    np.testing.assert_allclose(trace, [0, work], atol=1e-14, rtol=0)
