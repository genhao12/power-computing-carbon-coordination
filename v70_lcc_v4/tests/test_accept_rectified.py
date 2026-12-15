"""Independent acceptance gates must fail under the relevant counterexamples."""
from types import SimpleNamespace

import numpy as np
import pytest

from v70_lcc_v4.accept_rectified import (
    attributes,
    census,
    check_probe,
    converted,
    index,
    job_check,
    limits,
    number,
    verify_input,
)
from v70_lcc_v4.controlled import experiment_matrix


@pytest.mark.parametrize("status", ["INFEASIBLE", "NO_SOLUTION", "NO_SOLUTION_4", "NO_SOLUTION_9"])
def test_no_incumbent_must_not_be_used_as_real_zero(status):
    row = dict(status=status, cost="", emissions="", curtailment="")
    check_probe(row)
    with pytest.raises(ValueError, match="infeasible point"):
        check_probe(dict(row, cost="0", emissions="0", curtailment="0"))


def test_public_units_detect_legacy_kwh_and_wrong_scale():
    amounts = converted([dict(task_id="a", gpu_h="1", gpu_power_w="300")])
    assert amounts == {"a": 0.0003}
    assert verify_input([dict(task_id="a", energy_mwh=0.0012)], amounts, 4) == 0.0012
    with pytest.raises(ValueError, match="GPU MWh"):
        verify_input([dict(task_id="a", energy_mwh=0.3)], amounts, 1)
    with pytest.raises(ValueError, match="GPU MWh"):
        verify_input([dict(task_id="a", energy_mwh=0.0003)], amounts, 2)


@pytest.mark.parametrize("fraction,expected", [(0.0, 0), (0.99, 0), (1.0, 1)])
def test_small_jobs_require_positive_useful_delivery(fraction, expected):
    work = 7.08e-8
    j = SimpleNamespace(
        task_id="job",
        energy_mwh=work,
        arrival=0,
        deadline=1,
        origin_site=0,
        migratable=True,
        data_gb=4.0,
    )
    row = dict(
        task_id="job",
        arrival=0,
        deadline=1,
        origin_site=0,
        energy_mwh=work,
        assigned_site=1,
        executed_mwh=work * fraction,
    )
    events = [
        dict(
            task_id="job",
            slot=1,
            site=1,
            executed_mwh=work * fraction,
            migration_overhead_mwh=0.008,
        )
    ]
    jobs, _, _, _ = job_check([row], events, [j], "S4", 2)
    assert jobs["complete_jobs"] == expected


def test_nonfinite_and_duplicate_data_fail_closed():
    with pytest.raises(ValueError, match="nonfinite"):
        number("nan")
    with pytest.raises(ValueError, match="duplicate"):
        index([dict(case="a"), dict(case="a")], "case")


@pytest.fixture
def dispatch():
    net = SimpleNamespace(
        pmin=np.zeros(2),
        pmax=np.full(2, 150.0),
        gen=np.array([[1, 0, 0, 10, 0], [2, 0, 0, 30, -5]]),
        vmin=np.array([0.94, 0.94]),
        vmax=np.array([1.06, 1.06]),
        ramp=np.array([50.0, 50.0]),
        rate=np.array([100.0]),
    )
    flow = dict(
        pg=np.array([90.0, 10.0]),
        qg=np.array([3.0, 2.0]),
        vm=np.array([1.0, 1.0]),
        branch_s_from_mva=np.array([80.0]),
        branch_s_to_mva=np.array([81.0]),
    )
    return net, flow


@pytest.mark.parametrize(
    "key,wrong,message",
    [
        ("pg", -1.0, "p_excess"),
        ("qg", -0.5, "q_excess"),
        ("qg", 10.2, "q_excess"),
        ("vm", 0.9399, "voltage_excess"),
        ("branch_s_from_mva", 100.1, "loading_excess"),
        ("branch_s_to_mva", 100.1, "loading_excess"),
    ],
)
def test_enforce_every_limit_including_slack_and_both_branch_ends(dispatch, key, wrong, message):
    net, flow = dispatch
    assert max(limits(net, flow, None).values()) == 0.0
    flow[key][0] = wrong
    with pytest.raises(ValueError, match=message):
        limits(net, flow, None)


def test_ramp_must_use_previous_hour(dispatch):
    net, flow = dispatch
    with pytest.raises(ValueError, match="ramp_excess"):
        limits(net, flow, np.array([30.0, 10.0]))


def test_receiving_end_tracking_with_loss():
    net = SimpleNamespace(nbus=2, gen_idx=[0], f=np.array([0]), t=np.array([1]))
    pf = dict(branch_p_from_mw=np.array([10.0]), branch_loss_mw=np.array([1.0]))
    # 9 MW net imports + 1 MW local green. 5 MW at bus 1 receives 4.5 MW thermal.
    carbon, green = attributes(
        net,
        np.array([10.0]),
        np.array([0.0, 1.0]),
        np.array([0.6]),
        pf,
        np.array([5.0]),
        np.array([1]),
    )
    np.testing.assert_allclose([carbon, green], [2.7, 0.5])


def test_inventory_keeps_unexecuted_rows_and_rejects_stale_protocol():
    matrix = list(experiment_matrix())
    rows = [
        dict(group=g, case=c.name, treatment=m, status="no_fixed_reference", protocol="current")
        for g, c, modes in matrix
        for m in modes
    ]
    assert len(census(rows, rows, [], [], matrix, "current")) == 562
    with pytest.raises(ValueError, match="matrix coverage"):
        census(rows, rows[:-1], [], [], matrix, "current")
    with pytest.raises(ValueError, match="protocol"):
        census(rows, rows, [], [], matrix, "old")
    rows[0]["status"] = "executed"
    with pytest.raises(ValueError, match="AC scope"):
        census(rows, rows, [], [], matrix, "current")
