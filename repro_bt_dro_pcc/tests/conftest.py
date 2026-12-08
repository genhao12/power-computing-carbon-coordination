"""Shared fixtures for the reproduction test-suite."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from bt_dro import config as C, data, model  # noqa: E402


@pytest.fixture(scope="session")
def ds():
    return data.build_dataset(force=False)


@pytest.fixture(scope="session")
def servers():
    return model.fixed_servers()


@pytest.fixture(scope="session")
def sol1(ds, servers):
    return model.FastModel(C.CASES[0], servers, ds, quotas=None).solve()


@pytest.fixture(scope="session")
def quotas(sol1):
    import numpy as np
    return C.CARBON_QUOTA_FRAC * np.array(sol1.metrics["emissions_mg"])


@pytest.fixture(scope="session")
def sol4(ds, servers, quotas):
    return model.FastModel(C.CASES[3], servers, ds, quotas=quotas).solve()


@pytest.fixture(scope="session")
def case6(ds, servers, quotas):
    active = model.screening_pairs(C.CASES[5], servers, ds, quotas, C.RHO)
    model6 = model.FastModel(C.CASES[5], servers, ds, quotas, rho=C.RHO,
                             active_pairs=active)
    return model6.solve()


@pytest.fixture(scope="session")
def active6(ds, servers, quotas):
    return model.screening_pairs(C.CASES[5], servers, ds, quotas, C.RHO)
