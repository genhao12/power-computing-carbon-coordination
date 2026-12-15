from types import SimpleNamespace as NS

import numpy as np
import pytest
from v70_lcc_v4 import forecast_sensitivity as fs


@pytest.mark.parametrize("policy", ["rolling", "perfect"])
def test_information_applies_to_dispatch_feedback_and_repeated_solves(monkeypatch, policy):
    actual = np.array([[10.], [20.], [30.]])
    da = actual * 1.1
    renew = NS(available_mw=actual[:, 0] * 2, forecast_mw=da[:, 0] * 2)
    sc = NS(slots=3, base_load_mw=actual, base_load_forecast_mw=da,
            net=NS(pd=np.array([10.]), qd=np.array([5.])),
            base_q_mvar=actual * .5, renewables=[renew])

    def check(view, stop):
        target = np.vstack([actual[:stop], da[stop:]])
        np.testing.assert_array_equal(view.base_load_mw, target)
        np.testing.assert_array_equal(view.base_q_mvar, target * .5)
        np.testing.assert_array_equal(view.renewables[0].available_mw, target[:, 0] * 2)

    def solve(cfg, local, inp, **kwargs):
        check(local, expected_stop(inp))

    def expected_stop(inp):
        return 0 if inp.mode == "da" else (3 if policy == "perfect" else inp.horizon[0]+1)

    def treatment(cfg, local, ref, mode):
        check(local, 0)
        for stage, t in [("da", 0), ("id", 0), ("id", 0), ("id", 1), ("id", 2)]:
            inp = NS(mode=stage, horizon=list(range(t, 3)))
            fs.runner.solve_horizon(cfg, local, inp)
            # The subsequent AC feedback and dynamic carbon calculations read
            # from the same object as the optimizer.
            check(local, expected_stop(inp))
            check(sc, 3)
        return {}

    monkeypatch.setattr(fs.runner, "solve_horizon", solve)
    monkeypatch.setattr(fs, "treatment", treatment)
    fs.schedule({}, sc, None, "S4", policy)
    assert fs.runner.solve_horizon is solve


def test_failed_pair_is_retained_without_a_zero_effect():
    rows = []
    for d in fs.DATES:
        for s in fs.SEEDS:
            for info in fs.INFORMATION:
                for mode in ("S0", "S4"):
                    rows.append(dict(date=d, error_seed=s, information=info, treatment=mode,
                                     status="executed", eligible=True, input_hash=(d,s),
                                     curtailment_mwh=1., emissions_t=1., total_cost_cny=1.,
                                     p95_start_wait_h=0.))
    rows[0].update(status="day_ahead_failed", eligible=False)
    pairs = fs.paired_rows(rows)
    assert len(pairs) == 8
    assert pairs[0]["delta_curtailment_mwh"] is None
    assert not pairs[0]["paired"]
    assert pairs[1]["delta_curtailment_mwh"] == 0
    rows[0]["input_hash"] = "different"
    with pytest.raises(ValueError, match="unmatched"):
        fs.paired_rows(rows)
