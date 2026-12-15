"""C1 regression checks use the archived 30-job selection, without changing it."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from v70_lcc_v4.data_io.alibaba_v2020 import (
    build_job_catalog, main, rebuild_sample, validate_gpu_energy,
)
from v70_lcc_v4.scenario_public import _load_tasks

DATA = Path(__file__).resolve().parents[2] / "data_processed"
OLD = DATA / "alibaba_v2020_24h.csv"
NEW = DATA / "alibaba_v2020_24h_mwh.csv"
SITES = [{"name": n, "bus": b} for n, b in (("DC-N", 4), ("DC-C", 9), ("DC-S", 13))]


def test_one_gpu_hour_at_300_w_is_three_tenths_of_a_kwh(tmp_path):
    source = tmp_path / "pai_task_table.csv"
    source.write_text("job1,task1,1,Terminated,1,3601,0,0,100,MISC\n", encoding="utf-8")
    record = build_job_catalog(source).iloc[0]
    assert record.gpu_h == 1
    assert record.gpu_power_w == 300
    assert record.energy_mwh == pytest.approx(0.0003, abs=1e-15)


def test_rebuild_preserves_all_other_fields_and_is_idempotent(tmp_path):
    rebuilt = tmp_path / NEW.name
    main(["--rebuild-sample", str(OLD), "--out", str(rebuilt)])
    for path in (OLD, NEW):
        src = pd.read_csv(path, dtype=str, keep_default_na=False).drop(
            columns=["energy_unit", "energy_mwh"], errors="ignore")
        pd.testing.assert_frame_equal(
            src, pd.read_csv(rebuilt, dtype=str, keep_default_na=False)[src.columns])
    assert rebuilt.read_text(encoding="utf-8-sig") == NEW.read_text(encoding="utf-8-sig")
    again = tmp_path / "repeat.csv"
    rebuild_sample(rebuilt, again)
    assert rebuilt.read_bytes() == again.read_bytes()
    with pytest.raises(ValueError, match="separate output"):
        rebuild_sample(again, again)


@pytest.mark.parametrize("scale", [0.5, 1.0, 2.0, 4.0, 6.0, 8.0, 10.0])
def test_each_scaled_task_keeps_its_window_and_origin(scale):
    raw = pd.read_csv(OLD, float_precision="round_trip").set_index("task_id")
    jobs = _load_tasks(NEW, sites=SITES, energy_scale=scale)
    assert len(jobs) == len(raw) == 30
    assert set(j.task_id for j in jobs) == set(raw.index)
    for j in jobs:
        r = raw.loc[j.task_id]
        assert SITES[j.origin_site]["name"] == r.origin_site
        assert (j.arrival, j.deadline, j.data_gb) == (r.arrival_slot, r.deadline_slot, r.data_gb)
        assert j.energy_mwh == pytest.approx(r.gpu_h * r.gpu_power_w * scale / 1e6,
                                            rel=1e-12, abs=1e-17)
    assert sum(j.energy_mwh for j in jobs) == pytest.approx(0.03539991713888888 * scale, abs=1e-14)


def test_legacy_values_cannot_be_used_as_corrected_energy(tmp_path):
    old = pd.read_csv(OLD)
    with pytest.raises(ValueError, match="GPU energy"):
        validate_gpu_energy(old)
    target = tmp_path / NEW.name
    target.write_bytes(OLD.read_bytes())
    with pytest.raises(ValueError, match="GPU energy"):
        _load_tasks(target, sites=SITES)
    frame = pd.read_csv(NEW, float_precision="round_trip")
    marked = tmp_path / "marked.csv"
    frame.loc[0, "energy_mwh"] *= 1000
    frame.to_csv(marked, index=False)
    with pytest.raises(ValueError, match="ALI-V2020-001"):
        _load_tasks(marked, sites=SITES)
    for scale in (0, -1, np.nan, np.inf):
        with pytest.raises(ValueError, match="energy scale"):
            _load_tasks(NEW, sites=SITES, energy_scale=scale)


def test_controlled_groups_receive_validated_sample(monkeypatch):
    from v70_lcc_v4 import controlled
    from v70_lcc_v4.data_io.era5 import COORDS

    assert controlled.PUBLIC_TASKS.resolve() == NEW.resolve()
    monkeypatch.chdir(DATA.parent)
    for lat, lon in COORDS.values():
        archive = DATA.parent / "data_raw/era5" / f"{lat:.4f}_{lon:.4f}_2023-01-01_2023-12-31.json"
        if not archive.exists():
            pytest.skip("Offline weather archive is absent")
    weather = next(c for g, c, _ in controlled.experiment_matrix() if g == "weather")
    scale = next(c for g, c, _ in controlled.experiment_matrix() if g == "scale" and c.scale == 4)
    for group, case, multiplier in [("weather", weather, 1), ("scale", scale, 4)]:
        _, sc = controlled.make_case(group, case)
        assert len(sc.tasks) == 30
        assert sc.metadata["total_batch_mwh"] == pytest.approx(0.03539991713888888 * multiplier, abs=1e-13)
        assert controlled.fixed_reference(sc) is not None
