# -*- coding: utf-8 -*-
"""Wait for Batch B/C/D summaries, then rebuild report/acceptance package."""
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WAIT = ["batch_b", "batch_c", "batch_d"]
LOG = ROOT / "results" / "v70_lcc_v4" / "finish.log"

def main():
    t0 = time.time()
    while time.time() - t0 < 3 * 3600:
        done = [w for w in WAIT if (ROOT / "results" / "v70_lcc_v4" / w / "summary.csv").exists()]
        msg = "waiting summaries: %s (done: %s)" % (
            [w for w in WAIT if w not in done], done)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%H:%M:%S ") + msg + "\n")
        print(msg, flush=True)
        if len(done) == len(WAIT):
            break
        time.sleep(60)
    r = subprocess.run(["D:/Anaconda/python.exe", "-m", "v70_lcc_v4.acceptance_v3",
                        "--zip", "acceptance/v70_lcc_v4_public_data_acceptance.zip"],
                       cwd=str(ROOT), capture_output=True, text=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(r.stdout + "\n" + r.stderr + "\n")
    print(r.stdout)
    print(r.stderr)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
