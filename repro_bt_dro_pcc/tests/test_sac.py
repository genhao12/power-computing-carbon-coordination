"""SAC block-model and action-mapping tests (3 items)."""

import numpy as np

from bt_dro import config as C, data, sac


def test_decode_servers_bounds():
    for a in (-5.0, -1.0, 0.0, 1.0, 5.0):
        s = sac.decode_servers(np.full(len(C.DCS), a))
        for d, dc in enumerate(C.DCS):
            assert dc.s_min <= s[d] <= dc.s_max


def test_decode_servers_monotone():
    lo = sac.decode_servers(np.full(len(C.DCS), -0.5))
    hi = sac.decode_servers(np.full(len(C.DCS), 0.5))
    assert np.all(hi >= lo)


def test_block_state_and_reward(ds):
    st = sac.block_state(ds, 2)
    assert st.shape == (sac.STATE_DIM,)
    assert np.all(np.isfinite(st))
    servers = {d: np.full(C.HORIZON, int(round(0.9 * dc.s_max)))
               for d, dc in enumerate(C.DCS)}
    r = sac.reward_block(ds, 2, np.array([servers[d][0] for d in range(len(C.DCS))]))
    assert np.isfinite(r) and r < 0
    assert sac.idle_it_energy(servers) > 0
