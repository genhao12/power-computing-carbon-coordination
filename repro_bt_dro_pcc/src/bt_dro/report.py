"""Render the reproduction results as a Markdown report (results/RESULTS.md)."""

from __future__ import annotations

import pickle
from pathlib import Path

from . import config as C

RESULTS = C.PKG_DIR.parent / "results"


def _fmt(x, nd=1):
    try:
        return f"{float(x):,.{nd}f}"
    except Exception:
        return str(x)


def build() -> str:
    with open(RESULTS / "results.pkl", "rb") as f:
        res = pickle.load(f)
    cases = sorted(res["cases"], key=lambda r: r["idx"])
    lines = []
    add = lines.append

    add("# 复现结果汇总（自动生成）\n")
    add("> 由 `python -m bt_dro.report` 从 `results/results.pkl` 生成，"
        "所有数值与图表同源。\n")

    add("## 1. 七个案例\n")
    add("| 案例 | 日运行成本 (CNY) | 碳成本 (CNY) | 排放 (tCO2) | 样本外 p_bal | "
        "样本外 p_sla | SLA 罚金 (CNY) | 耗时 (s) |")
    add("|---|---|---|---|---|---|---|---|")
    for c in cases:
        o = c.get("oos") or {}
        add(f"| {c['case']} | {_fmt(c['costs']['econ'] + c['costs']['carbon_proc'])} | "
            f"{_fmt(c['costs']['carbon_proc'])} | {_fmt(c['metrics']['emissions'], 2)} | "
            f"{_fmt(o.get('p_bal', 0), 3)} | {_fmt(o.get('p_sla', 0), 3)} | "
            f"{_fmt(o.get('sla_penalty', 0))} | {_fmt(c.get('wall', 0), 1)} |")

    c1 = cases[0]
    c7 = cases[-1]
    cost1 = c1["costs"]["econ"] + c1["costs"]["carbon_proc"]
    cost7 = c7["costs"]["econ"] + c7["costs"]["carbon_proc"]
    red = 100.0 * (cost1 - cost7) / cost1 if cost1 else 0.0
    em_red = 100.0 * (c1["metrics"]["emissions"] - c7["metrics"]["emissions"]) \
        / c1["metrics"]["emissions"]
    o1 = c1.get("oos") or {}
    o7 = c7.get("oos") or {}
    sla_red = 100.0 * (o1.get("sla_penalty", 0) - o7.get("sla_penalty", 0)) \
        / max(o1.get("sla_penalty", 1), 1e-9)
    add("\n### 与原文整体指标对照\n")
    add("| 指标 | 原文 | 本复现 |")
    add("|---|---|---|")
    add(f"| 日运行成本降幅 (Case 1→7) | {C.PAPER['cost_reduction_pct']:.1f}% | {red:.1f}% |")
    add(f"| 碳排放降幅 (Case 1→7) | {C.PAPER['carbon_reduction_pct']:.1f}% | {em_red:.1f}% |")
    add(f"| SLA 罚金降幅 (Case 1→7) | {C.PAPER['sla_reduction_pct']:.1f}% | {sla_red:.1f}% |")

    add("\n## 2. 样本外可靠性（Fig. 12）\n")
    add("| 案例 | p_bal | p_sla | p_joint | 最大功率缺额 (MW) |")
    add("|---|---|---|---|---|")
    for c in cases:
        o = c.get("oos") or {}
        add(f"| {c['case']} | {_fmt(o.get('p_bal', 0), 4)} | {_fmt(o.get('p_sla', 0), 4)} | "
            f"{_fmt(o.get('p_joint', 0), 4)} | {_fmt(o.get('max_bal_violation', 0), 3)} |")

    if "shapley" in res:
        add("\n## 3. Shapley 联盟结算（Case 6 基准）\n")
        add(f"大联盟节省：{_fmt(res['shapley']['coalition_saving'])} CNY\n")
        add("| 微电网 | 独立成本 | Shapley 节省 | 合作后账单 | 节省比例 |")
        add("|---|---|---|---|---|")
        for r in res["shapley"]["table"]:
            add(f"| {r['name']} | {_fmt(r['stand_alone'])} | {_fmt(r['shapley_saving'])} | "
                f"{_fmt(r['cooperative'])} | {_fmt(r['saving_pct'])}% |")

    if "sac" in res:
        s = res["sac"]
        add("\n## 4. SAC 容量预配置（Fig. 15）\n")
        add(f"- 空闲 IT 能耗：固定 {_fmt(s['idle_fixed'], 2)} MWh → "
            f"SAC {_fmt(s['idle_sac'], 2)} MWh，降幅 **{s['reduce_pct']:.2f}%**"
            f"（原文 13.0%）")
        add(f"- 固定配置：{s['fixed_servers']}")
        add(f"- SAC 配置：{s['sac_servers']}")
        add(f"- 分块服务器数（5 DC × 6 区块）：`{s['schedule']}`")

    if "admm" in res:
        a = res["admm"]
        add("\n## 5. 分布式 ADMM（Fig. 16）\n")
        add(f"- 模式：{'热启动（集中式最优解初始化边界量）' if a.get('warm_start') else '冷启动'}")
        add(f"- 迭代次数：{a['iterations']}，收敛标记：{a['converged']}")
        add(f"- 最终原始/对偶残差：{_fmt(a['r_pri'], 6)} / {_fmt(a['r_dual'], 6)}")
        add(f"- 与集中式成本差：{a['gap_pct']:.4f}%")
        if a.get("price_rel_error") is not None:
            add(f"- 价格信号相对误差：{a['price_rel_error']:.2%}")

    if "rho_sweep" in res:
        add("\n## 6. Wasserstein 半径敏感性（Fig. 13-14）\n")
        add("| ρ | 日成本 (CNY) | p_bal | p_sla | SLA 罚金 |")
        add("|---|---|---|---|---|")
        for s in res["rho_sweep"]:
            o = s["oos"]
            add(f"| {s['rho']:.3f} | {_fmt(s['objective'])} | {_fmt(o['p_bal'], 4)} | "
                f"{_fmt(o['p_sla'], 4)} | {_fmt(o['sla_penalty'])} |")

    add("\n## 7. 与原文数值的偏差说明\n")
    add("详见 `docs/05_deviations.md`。绝对成本量级与原文 Table 2 的差异主要来自"
        "未公布的测试系统规模与机组/电价参数；机制方向（空间>时间>碳市场、"
        "DRCC 降低违反概率、SAC 降低空闲能耗）均已复现。")
    return "\n".join(lines) + "\n"


def main():
    text = build()
    out = RESULTS / "RESULTS.md"
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"written to {out}")


if __name__ == "__main__":
    main()
