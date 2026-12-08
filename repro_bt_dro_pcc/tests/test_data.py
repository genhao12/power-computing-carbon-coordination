"""Input-data generation tests (6 items)."""

import numpy as np

from bt_dro import config as C, data


def test_dataset_keys(ds):
    for key in ("load", "ren", "arr_int", "arr_bat"):
        for tag in ("train", "test", "nom", "std", "mean"):
            assert f"{key}_{tag}" in ds, f"missing {key}_{tag}"


def test_dataset_shapes(ds):
    n_mg, n_dc, T = len(C.MGS), len(C.DCS), C.HORIZON
    assert ds["load_train"].shape == (C.N_TRAIN, n_mg, T)
    assert ds["ren_test"].shape == (C.N_TEST, n_mg, T)
    assert ds["arr_int_train"].shape == (C.N_TRAIN, n_dc, T)
    assert ds["arr_bat_nom"].shape == (n_dc, T)


def test_profiles_positive(ds):
    for key in ("load", "ren", "arr_int", "arr_bat"):
        for tag in ("train", "test", "nom"):
            assert np.all(ds[f"{key}_{tag}"] >= -1e-9)
    assert np.all(ds["load_nom"] > 0)
    assert np.all(ds["ren_nom"] > 0)


def test_samples_disjoint(ds):
    assert not np.allclose(ds["load_train"][0], ds["load_test"][0])
    assert ds["load_train"].shape[0] == C.N_TRAIN
    assert ds["load_test"].shape[0] == C.N_TEST


def test_std_positive(ds):
    for key in ("load", "ren", "arr_int", "arr_bat"):
        assert np.all(ds[f"{key}_std"] >= 0)
        assert np.any(ds[f"{key}_std"] > 0)


def test_simulation_reproducible():
    a = data.simulate_days(3, C.SEED_DATA)
    b = data.simulate_days(3, C.SEED_DATA)
    for k in a:
        assert np.array_equal(a[k], b[k])
    c = data.simulate_days(3, C.SEED_DATA + 1)
    assert not np.array_equal(a["load"], c["load"])
