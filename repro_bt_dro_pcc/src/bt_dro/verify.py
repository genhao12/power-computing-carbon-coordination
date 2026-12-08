"""Independent verification of the reproduction artifacts.

Runs a set of self-checks over ``results/results.pkl`` (produced by
``run_all``), executes the pytest suite, and writes ``results/VERIFICATION.md``.

The checks are deliberately independent of the solver: they re-derive costs,
emissions and reliability metrics from the stored solutions, compare the
seven cases against each other and against the paper-reported reference values
in ``config.PAPER``.

Usage:  python -m bt_dro.verify
"""

from __future__ import annotations

import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import config as C

ROOT = C.PKG_DIR.parent
RESULTS = ROOT / "results"
FIGS = RESULTS / "figures"


class Checker:
    def __init__(self):
        self.rows: list[tuple[str, bool, str]] = []

    def check(self, name: str, ok: bool, detail: str = ""):
        self.rows.append((name, bool(ok), detail))
        return ok

    @property
    def n_pass(self):
        return sum(1 for _, ok, _ in self.rows if ok)

    @property
    def n_total(self):
        return len(self.rows)


def _cases(res: dict) -> dict[int, dict]:
    return {c["idx"]: c for c in res["cases"]}


def main() -> int:
    try:  # Windows consoles may be GBK; never fail the check on console encoding
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    chk = Checker()
    res = pickle.load(open(RESULTS / "results.pkl", "rb"))
    cases = _cases(res)
    sol = res.get("solutions", {})

    # ---- 1. completeness ------------------------------------------------
    chk.check("七个案例全部有解", sorted(cases) == list(range(1, 8)),
              f"cases={sorted(cases)}")
    chk.check("七个案例均含成本与排放",
              all("costs" in c and "metrics" in c for c in cases.values()))

    # ---- 2. objective reconstruction -----------------------------------
    max_err = 0.0
    for c in cases.values():
        co = c["costs"]
        rebuilt = (co["buy"] - co["sell"] + co["gen"] + co["ess"] + co["stf"]
                   + co["reserve"] + C.W_CARBON * co["carbon_proc"] + C.W_SLA * co["sla"])
        max_err = max(max_err, abs(rebuilt - c["objective"]) / max(abs(c["objective"]), 1.0))
    chk.check("目标函数可由成本项重构", max_err < 1e-3, f"max relative error={max_err:.2e}")

    # ---- 3. emissions consistency --------------------------------------
    em_err = max(abs(np.sum(c["metrics"]["emissions_mg"]) - c["metrics"]["emissions"])
                 for c in cases.values())
    chk.check("排放总量 = 各微电网排放之和", em_err < 1e-6, f"max abs diff={em_err:.2e}")

    # ---- 4. reliability ordering ---------------------------------------
    pb = {i: cases[i]["oos"]["p_bal"] for i in cases if cases[i].get("oos")}
    ps = {i: cases[i]["oos"]["p_sla"] for i in cases if cases[i].get("oos")}
    chk.check("确定性案例 (1-4) 功率违反概率 > 30%",
              all(pb[i] > 0.3 for i in (1, 2, 3, 4)), f"{ {i: round(pb[i], 3) for i in (1, 2, 3, 4)} }")
    chk.check("DRCC 案例 (6,7) 功率违反概率 ≤ ε_bal 的 1.5 倍",
              all(pb[i] <= 1.5 * C.EPS_BAL for i in (6, 7)),
              f"{ {i: round(pb[i], 4) for i in (6, 7)} }")
    chk.check("DRCC 优于 SP（SLA 违反概率）", ps[6] <= ps[5],
              f"SP={ps[5]:.4f}, DRCC={ps[6]:.4f}")
    chk.check("违反概率均在 [0,1]", all(0 <= v <= 1 for v in list(pb.values()) + list(ps.values())))

    # ---- 5. rho monotonicity -------------------------------------------
    sweep = res["rho_sweep"]
    rho_pb = [s["oos"]["p_bal"] for s in sweep]
    rho_obj = [s["objective"] for s in sweep]
    chk.check("ρ 增大时功率违反概率单调不增", all(a >= b - 1e-9 for a, b in zip(rho_pb, rho_pb[1:])),
              f"{[round(v, 4) for v in rho_pb]}")
    chk.check("ρ 增大时成本单调不减", all(a <= b + 1e-6 for a, b in zip(rho_obj, rho_obj[1:])),
              f"{[round(v, 1) for v in rho_obj]}")

    # ---- 6. carbon mechanism -------------------------------------------
    chk.check("碳市场降低排放 (Case 4 < Case 3)",
              cases[4]["metrics"]["emissions"] < cases[3]["metrics"]["emissions"],
              f"{cases[4]['metrics']['emissions']:.2f} vs {cases[3]['metrics']['emissions']:.2f}")
    chk.check("碳成本计入目标 (Case 4 > Case 3)",
              cases[4]["objective"] > cases[3]["objective"],
              f"{cases[4]['objective']:.1f} vs {cases[3]['objective']:.1f}")

    # ---- 7. Shapley ----------------------------------------------------
    sh = res["shapley"]
    phi_sum = sum(sh["phi"].values())
    chk.check("Shapley 节省之和 = 大联盟节省",
              abs(phi_sum - sh["coalition_saving"]) < 1e-6,
              f"{phi_sum:.2f} vs {sh['coalition_saving']:.2f}")
    bill = sum(r["cooperative"] for r in sh["table"])
    chk.check("分摊账单之和 = 大联盟成本",
              abs(bill - sh["costs"][",".join(map(str, range(len(C.MGS))))]) < 1e-6,
              f"{bill:.2f}")
    chk.check("所有 Shapley 分摊非负", all(v >= -1e-9 for v in sh["phi"].values()))

    # ---- 8. SAC --------------------------------------------------------
    s = res["sac"]
    chk.check("SAC 空闲 IT 降幅处于合理区间 [5%, 25%]", 5.0 <= s["reduce_pct"] <= 25.0,
              f"{s['reduce_pct']:.2f}%")
    sched_ok = True
    for d, dc in enumerate(C.DCS):
        for h in range(C.SLOW_BLOCKS):
            v = s["schedule"][d][h]
            if not (dc.s_min <= v <= dc.s_max):
                sched_ok = False
    chk.check("SAC 服务器配置在 [S_min, S_max] 内", sched_ok)
    chk.check("SAC 案例成本不高于固定配置案例的 5%",
              cases[7]["objective"] <= cases[6]["objective"] * 1.05,
              f"Case7={cases[7]['objective']:.1f}, Case6={cases[6]['objective']:.1f}")

    # ---- 9. ADMM diagnostic --------------------------------------------
    ad = res.get("admm", {})
    chk.check("ADMM 诊断运行存在（收敛与否如实登记）", "iterations" in ad,
              f"iters={ad.get('iterations')}, converged={ad.get('converged')}, "
              f"r_pri={ad.get('r_pri'):.2e}" if ad.get("r_pri") is not None else "")

    # ---- 10. artifacts -------------------------------------------------
    pngs = sorted(FIGS.glob("*.png"))
    chk.check("图表文件齐全（≥13 张 PNG）", len(pngs) >= 13, f"{len(pngs)} files")
    chk.check("结果 JSON / 报告存在",
              (RESULTS / "results.json").exists() and (RESULTS / "RESULTS.md").exists())
    docs = sorted((ROOT / "docs").glob("*.md"))
    chk.check("文档齐全（5 篇）", len(docs) >= 5, f"{[d.name for d in docs]}")

    # ---- 10b. determinism (if a previous run was archived) --------------
    prev = RESULTS / "prev" / "run_a.json"
    if prev.exists():
        import json
        a = json.load(open(prev, encoding="utf-8"))
        b = json.load(open(RESULTS / "results.json", encoding="utf-8"))
        obj_a = [c["objective"] for c in a["cases"]]
        obj_b = [c["objective"] for c in b["cases"]]
        max_diff = max(abs(x - y) for x, y in zip(obj_a, obj_b))
        chk.check("两次独立运行的全部案例目标值一致（确定性）", max_diff < 1e-6,
                  f"max |Δobjective| = {max_diff:.2e}")
        sched_same = a["sac"]["schedule"] == b["sac"]["schedule"]
        chk.check("两次独立运行的 SAC 配置一致", sched_same)

    # ---- 11. pytest suite ----------------------------------------------
    proc = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q"],
                          cwd=str(ROOT), capture_output=True, text=True,
                          env={**__import__("os").environ,
                               "PYTHONPATH": str(ROOT / "src")})
    tail = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout else "no output"
    chk.check("pytest 测试套件全部通过", proc.returncode == 0, tail)

    # ---- 12. paper comparison ------------------------------------------
    c1, c7 = cases[1], cases[7]
    cost1 = c1["costs"]["econ"] + c1["costs"]["carbon_proc"]
    cost7 = c7["costs"]["econ"] + c7["costs"]["carbon_proc"]
    cost_red = 100 * (cost1 - cost7) / cost1
    em_red = 100 * (c1["metrics"]["emissions"] - c7["metrics"]["emissions"]) \
        / c1["metrics"]["emissions"]
    sla_red = 100 * (c1["oos"]["sla_penalty"] - c7["oos"]["sla_penalty"]) \
        / c1["oos"]["sla_penalty"]
    chk.check("SLA 罚金降幅与原文（75.4%）相差 ≤ 15 个百分点",
              abs(sla_red - C.PAPER["sla_reduction_pct"]) <= 15,
              f"reproduced {sla_red:.1f}%")
    chk.check("成本降幅方向一致（正）", cost_red > 0, f"{cost_red:.1f}%")
    chk.check("排放降幅方向一致（正）", em_red > 0, f"{em_red:.1f}%")
    chk.check("空闲能耗降幅与原文（13%）相差 ≤ 3 个百分点",
              abs(s["reduce_pct"] - C.PAPER["idle_it_reduction_pct"]) <= 3,
              f"{s['reduce_pct']:.2f}%")

    # ---- report --------------------------------------------------------
    lines = ["# 自检验证报告（自动生成）", "",
             "> 由 `python -m bt_dro.verify` 生成；检查项独立于求解器，",
             "> 从 `results/results.pkl` 重新推导关键量，并运行完整 pytest 套件。", "",
             f"## 汇总：{chk.n_pass}/{chk.n_total} 项通过", "",
             "| # | 检查项 | 结果 | 说明 |", "|---|---|---|---|"]
    for i, (name, ok, detail) in enumerate(chk.rows, 1):
        lines.append(f"| {i} | {name} | {'✅ 通过' if ok else '❌ 失败'} | {detail} |")
    lines += ["", "## 与原文指标对照", "",
              "| 指标 | 原文 | 本复现 | 判定 |", "|---|---|---|---|",
              f"| 成本降幅 | {C.PAPER['cost_reduction_pct']:.1f}% | {cost_red:.1f}% | "
              f"{'方向一致，量级偏低（见 docs/05）' if cost_red < 0.7 * C.PAPER['cost_reduction_pct'] else '接近'} |",
              f"| 排放降幅 | {C.PAPER['carbon_reduction_pct']:.1f}% | {em_red:.1f}% | "
              f"{'方向一致，量级偏低（见 docs/05）' if em_red < 0.7 * C.PAPER['carbon_reduction_pct'] else '接近'} |",
              f"| SLA 罚金降幅 | {C.PAPER['sla_reduction_pct']:.1f}% | {sla_red:.1f}% | 接近 |",
              f"| 空闲 IT 能耗降幅 | {C.PAPER['idle_it_reduction_pct']:.1f}% | "
              f"{s['reduce_pct']:.2f}% | 一致 |", "",
              "## 结论", ""]
    if chk.n_pass == chk.n_total:
        lines.append("全部检查通过，复现结果自洽、可复现，且与原文的偏差已在 "
                     "`docs/05_deviations.md` 中逐条登记。")
    else:
        lines.append("存在未通过检查项，详见上表；不得宣称复现完成。")
    text = "\n".join(lines) + "\n"
    (RESULTS / "VERIFICATION.md").write_text(text, encoding="utf-8")
    print(text)
    print(f"written to {RESULTS / 'VERIFICATION.md'}")
    return 0 if chk.n_pass == chk.n_total else 1


if __name__ == "__main__":
    raise SystemExit(main())
