"""Refresh affected checkpoints of the original 5-DC run, keeping their input evidence."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import shutil

from .audit_controlled import read_json, require
from .controlled import OUT, experiment_matrix
from .run_controlled import checkpoint_valid, protocol_hash, run_point
from .runner import write_json


def main():
    change = OUT / "provenance" / "fallback_revision.json"
    if not change.is_file():
        return
    rev, stamp = read_json(change), protocol_hash()
    require(stamp == rev["after"], "different code revision")
    impacted = []
    counts = {"unaffected": 0, "new": 0}
    for group, case, modes in experiment_matrix():
        for mode in modes:
            path = OUT / group / case.name / mode
            target = path / "result.json"
            require(target.is_file(), "incomplete batch, wait for " + str(target))
            record = read_json(target)
            if checkpoint_valid(record, stamp):
                counts["new" if record["protocol"] == stamp else "unaffected"] += 1
                continue
            require(record["protocol"] == rev["before"], "different source revision")
            backup = OUT / "provenance" / "original" / path.relative_to(OUT)
            if not backup.exists():
                shutil.copytree(path, backup)
            require(read_json(backup / "result.json") == record, "original record differs")
            impacted.append((group, case, mode, stamp))
    if impacted:
        with ProcessPoolExecutor(max_workers=min(len(impacted), 4)) as pool:
            pending = [pool.submit(run_point, *args) for args in impacted]
            for future in pending:
                future.result()
    counts["rerun"] = [f"{g}/{c.name}/{m}" for g, c, m, _ in impacted]
    write_json(OUT / "provenance" / "fallback_recheck.json", counts)
    print(counts)


if __name__ == "__main__":
    main()
