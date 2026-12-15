"""Read a named paired case once. Supply the same source records to each session."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re

from .codex import ROOT, TeamError

PAPER = Path("paper_5dc_controlled")
RECTIFIED = Path("paper_5dc_controlled_v2")
FIELDS = (
    "group case treatment eligible status input_hash curtailment_mwh emissions_t total_cost_cny "
    "batch_executed_mwh p95_start_wait_h on_time_ratio batch_completion_rate interactive_shed_mwh "
    "da_capacity_total_server_h dc_green_energy_mwh dc_green_matching_rate ac_final_insecure_slots "
    "ramp_excess_mw"
).split()


def snapshot(case, *, study=False, root=ROOT):
    data = {}
    if not case and not study:
        return data
    if case and not re.fullmatch(r"[\w.-]+/[\w.-]+", case):
        raise TeamError("算例需采用 group/case 格式")
    paper = RECTIFIED if (root / RECTIFIED / "manifest.json").is_file() else PAPER
    manifest = json.loads((root / paper / "manifest.json").read_text(encoding="utf-8-sig"))
    hashes = {k.replace("\\", "/"): v for k, v in manifest.items()}

    def read(name):
        payload = (root / paper / name).read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        if digest != hashes.get(name):
            raise TeamError(f"{name} 与论文校验清单不一致")
        record = {"sha256": digest}
        data[(paper / name).as_posix()] = record
        return record, payload.decode("utf-8-sig")

    if case:
        for name in ("tables/summary.csv", "tables/power_pairs.csv"):
            record, text = read(name)
            rows = [
                r for r in csv.DictReader(io.StringIO(text)) if f"{r['group']}/{r['case']}" == case
            ]
            if name.endswith("/summary.csv"):
                if not rows or len({r["treatment"] for r in rows}) != len(rows):
                    raise TeamError(f"算例缺失或重复。{case}")
                rows = [{k: r[k] for k in FIELDS} for r in rows]
            else:
                record["direction"] = "S4 减 S0"
            record["rows"] = rows
    if study:
        for name in (
            "manuscript_zh.md",
            "tables/audit.json",
            "tables/power_audit.json",
            "tables/risk.csv",
            "tables/ieee39.csv",
            "tables/contributions.csv",
        ):
            record, text = read(name)
            record["content"] = text
        record, text = read("tables/statistics.json")
        record["content"] = json.loads(text)["S4-S0"]
    return data
