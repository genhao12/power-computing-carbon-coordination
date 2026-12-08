"""End-to-end reproduction of

    Liu et al., "Harnessing dynamic carbon intensity for energy-data
    co-optimization in internet data centers", Renewable Energy 256 (2026) 124626.

Usage
-----
    python run_all.py                # everything (cases -> sensitivity -> figures)
    python run_all.py --cases        # only the eight cases (Tab. 6 / Tab. 7)
    python run_all.py --sens         # only the sensitivity studies (Fig. 16-19)
    python run_all.py --figs         # only the figures, from the saved results

Outputs
-------
    results/tables/reproduced_cases.csv        Tab. 6 / Tab. 7, reproduced
    results/tables/comparison.csv              reproduced vs. published
    results/tables/sensitivity_*.csv           Fig. 16-19 data
    results/figures/*.png                      Fig. 5-19
    results/runs/case_arrays.npz               all decision variables
    results/runs/cases.json                    metrics + iteration history
    results/repro_log.txt                      run log
"""

from __future__ import annotations

import argparse
import platform
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from idc_repro import config as C, figures, runner, sensitivity  # noqa: E402
from idc_repro.ieee14 import DcNetwork                        # noqa: E402

LOG = ROOT / "results" / "repro_log.txt"


class Tee:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.f = path.open("w", encoding="utf-8")
        self.stdout = sys.stdout

    def write(self, s):
        self.stdout.write(s)
        self.f.write(s)

    def flush(self):
        self.stdout.flush()
        self.f.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", action="store_true")
    ap.add_argument("--sens", action="store_true")
    ap.add_argument("--figs", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    every = not (args.cases or args.sens or args.figs)

    sys.stdout = Tee(LOG)
    t_all = time.perf_counter()
    print("=" * 78)
    print("Reproduction of Liu et al., Renewable Energy 256 (2026) 124626")
    print(f"python {platform.python_version()} on {platform.platform()}")
    print(f"key parameters: lambda_eff={C.LAMBDA_EFF:,.0f} req/server/h, "
          f"data scale={C.DATA_SCALE}, carbon price={C.CARBON_PRICE} Yuan/t, "
          f"line rating={C.LINE_RATING_MW} MW")
    print("=" * 78)

    if every or args.cases:
        print("\n[1/3] eight cases (Tab. 5 -> Tab. 6 / Tab. 7)")
        t0 = time.perf_counter()
        out = runner.run_all(save=True, verbose=not args.quiet)
        df = runner.comparison_table(out["metrics"])
        df.to_csv(ROOT / "results" / "tables" / "comparison.csv", index=False)
        pd.set_option("display.width", 200)
        pd.set_option("display.max_columns", 40)
        show = df[["case", "cost_repro", "cost_paper", "cost_err",
                   "resp_repro", "resp_paper", "resp_err",
                   "curt_repro", "curt_paper",
                   "comp_repro", "comp_paper"]].round(3)
        print(show.to_string(index=False))
        head = C.PAPER_TABLE6[1][0]
        tail = C.PAPER_TABLE6[8][0]
        got_head = out["metrics"][1].operating_cost
        got_tail = out["metrics"][8].operating_cost
        print(f"\n  cost reduction Case 1 -> 8 : "
              f"{(got_head - got_tail) / got_head * 100:.3f} % "
              f"(paper (100870.913-80921.043)/100870.913 = "
              f"{(head - tail) / head * 100:.3f} %)")
        print(f"  carbon responsibility      : "
              f"{out['metrics'][1].carbon_responsibility:.3f} -> "
              f"{out['metrics'][8].carbon_responsibility:.3f} tCO2 "
              f"(paper 40.896 -> 11.448)")
        print(f"  renewable curtailment      : "
              f"{out['metrics'][1].curtailment_rate:.3f} -> "
              f"{out['metrics'][8].curtailment_rate:.3f} % "
              f"(paper 5.996 -> 1.210)")
        print(f"  complementarity metric     : "
              f"{out['metrics'][1].complementarity:.4f} -> "
              f"{out['metrics'][8].complementarity:.4f} "
              f"(paper 0.449 -> 0.465)")
        print(f"  done in {time.perf_counter() - t0:.1f} s")

    if every or args.sens:
        print("\n[2/3] sensitivity studies (Fig. 16-19)")
        t0 = time.perf_counter()
        net = DcNetwork.build()
        res = sensitivity.studies(net, verbose=not args.quiet)
        for k, v in res.items():
            print(f"  {k:12s}: {len(v)} points -> "
                  f"results/tables/sensitivity_{k}.csv")
        print(f"  done in {time.perf_counter() - t0:.1f} s")

    if every or args.figs:
        print("\n[3/3] figures")
        paths = figures.make_all()
        for p in paths:
            print(f"  {p.relative_to(ROOT)}")

    print(f"\nall done in {time.perf_counter() - t_all:.1f} s")
    sys.stdout = sys.stdout.stdout if hasattr(sys.stdout, "stdout") else sys.stdout
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
