"""Coalition game and Shapley settlement tests (4 items)."""

import numpy as np

from bt_dro import config as C, settlement


def _synthetic_game(n=5, weights=None):
    w = np.array(weights if weights is not None else [3.0, 2.0, 1.5, 1.0, 0.5])
    costs = {}
    from itertools import combinations
    for k in range(1, n + 1):
        for S in combinations(range(n), k):
            # sub-additive coalition cost; synergy depends on the coalition's
            # total weight, so a zero-weight player is a true dummy
            wS = float(w[list(S)].sum())
            costs[frozenset(S)] = wS * (1.0 - 0.02 * wS)
    savings = settlement.coalition_savings(costs)
    return costs, savings


def test_shapley_efficiency():
    costs, savings = _synthetic_game()
    phi = settlement.shapley_values(savings)
    total = sum(phi.values())
    grand = savings[frozenset(range(5))]
    assert abs(total - grand) < 1e-9


def test_shapley_null_player():
    # player 5 gives no synergy: its marginal is zero everywhere
    costs, savings = _synthetic_game(weights=[1.0, 1.0, 1.0, 1.0, 0.0])
    phi = settlement.shapley_values(savings)
    assert abs(phi[4]) < 1e-9


def test_shapley_nonnegative():
    _, savings = _synthetic_game()
    phi = settlement.shapley_values(savings)
    assert all(v >= -1e-9 for v in phi.values())


def test_allocation_sums_to_coalition_cost():
    costs, savings = _synthetic_game()
    phi = settlement.shapley_values(savings)
    table = settlement.allocation_table(costs, phi)
    total_bill = sum(r["cooperative"] for r in table)
    assert abs(total_bill - costs[frozenset(range(5))]) < 1e-6
    total_stand = sum(r["stand_alone"] for r in table)
    assert total_stand >= total_bill - 1e-9
