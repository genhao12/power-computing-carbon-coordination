# -*- coding: utf-8 -*-
"""System architecture diagram for the green-accommodation paper."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Circle, Rectangle
from matplotlib.lines import Line2D

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "paper" / "figures" / "fig_system_architecture.png"
OUT.parent.mkdir(exist_ok=True)

C_POWER = "#1f4e79"
C_COMP = "#c55a11"
C_CARBON = "#548235"
C_AC = "#c00000"
C_COORD = "#2f5597"
C_BG = "#f7f9fc"

fig, ax = plt.subplots(figsize=(13.2, 8.4), dpi=300)
ax.set_xlim(0, 13.2)
ax.set_ylim(0, 8.4)
ax.axis("off")
fig.patch.set_facecolor("white")


def box(x, y, w, h, fc, ec, lw=1.4, rad=0.10, alpha=0.96, z=2):
    p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0.02,rounding_size={rad}",
                       fc=fc, ec=ec, lw=lw, alpha=alpha, zorder=z)
    ax.add_patch(p)
    return p


def label(x, y, s, size=9, color="#222222", weight="normal", ha="center", va="center", z=5):
    ax.text(x, y, s, fontsize=size, color=color, weight=weight,
            ha=ha, va=va, zorder=z, linespacing=1.35)


def arrow(x1, y1, x2, y2, color, lw=1.6, style="-|>", rad=0.0, ls="-", z=4):
    p = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style,
                        mutation_scale=14, lw=lw, color=color,
                        connectionstyle=f"arc3,rad={rad}", linestyle=ls, zorder=z)
    ax.add_patch(p)


def tag(x, y, text, color):
    ax.text(x, y, text, fontsize=8.5, color=color, weight="bold",
            ha="center", va="center",
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=color, lw=1.0), zorder=6)


# ------------------------------------------------------------------ title
label(6.6, 8.12, "支撑绿电消纳的数据中心电—算—碳协同联动机制架构", 17, "#17365d", "bold")
label(6.6, 7.78, "算力灵活性 · 节点碳信号 · 系统碳预算 · 交流潮流反馈", 10.5, "#555555")

# ------------------------------------------------------------------ power
px, py, pw, ph = 0.35, 4.30, 3.65, 3.05
box(px, py, pw, ph, C_BG, C_POWER, 2.0, rad=0.12)
label(px + pw/2, py + ph - 0.27, "电力系统层", 12, C_POWER, "bold")
label(px + pw/2, py + ph - 0.58, "IEEE 14 节点交流网络", 9.5, "#333333")
label(px + 0.18, py + ph - 0.90,
      "火电机组 G1–G5\n风电 W1/W2 · 光伏 PV1/PV2\n节点负荷 · 支路容量 · 电压约束",
      8.2, "#333333", ha="left", va="top")

# mini network
nodes = {
    "G1": (0.78, 5.05), "G2": (1.35, 5.55), "G3": (2.05, 5.25),
    "B4": (2.55, 4.78), "B6": (1.70, 4.70), "B9": (2.95, 5.48),
    "B13": (2.25, 6.05), "W1": (0.65, 6.05), "PV1": (3.10, 4.55),
}
edges = [("G1","B4"),("G2","B6"),("G3","B9"),("W1","B4"),("PV1","B13"),
         ("B4","B6"),("B4","B9"),("B6","B13"),("B9","B13")]
for a, b in edges:
    ax.plot([nodes[a][0], nodes[b][0]], [nodes[a][1], nodes[b][1]],
            color="#8faadc", lw=1.1, zorder=3)
for name, (x, y) in nodes.items():
    if name.startswith("G"):
        fc, ec, r = "#dbe5f1", C_POWER, 0.10
    elif name.startswith("W"):
        fc, ec, r = "#e2f0d9", C_CARBON, 0.09
    elif name.startswith("PV"):
        fc, ec, r = "#fff2cc", "#bf9000", 0.09
    else:
        fc, ec, r = "white", C_POWER, 0.08
    ax.add_patch(Circle((x, y), r, fc=fc, ec=ec, lw=1.1, zorder=4))
    label(x, y, name, 6.2, "#333333")
label(1.82, 4.43, "IEEE 14 节点示意", 6.5, "#777777")

# ------------------------------------------------------------------ coordination
cx, cy, cw, ch = 4.60, 4.30, 3.95, 3.05
box(cx, cy, cw, ch, "#eef3fa", C_COORD, 2.0, rad=0.12)
label(cx + cw/2, cy + ch - 0.27, "电—算—碳协同调度层", 12, C_COORD, "bold")
label(cx + cw/2, cy + ch - 0.55, "统一运行入口 · 滚动 MILP", 8.6, "#555555")

# inner boxes
iy = cy + ch - 1.52
for i, (title, sub, col) in enumerate([
        ("日前—日内滚动优化", "机组 / 储能 / 任务迁移与延期", C_COORD),
        ("节点碳信号与碳预算", "CEF 节点碳强度 · Cap=(1−β)Eref", C_CARBON),
        ("算力回传与绿电消纳", "任务回传 · 可再生消纳 · 弃电最小", C_COMP)]):
    y = iy - i * 0.72
    box(cx + 0.18, y, cw - 0.36, 0.56, "white", col, 1.2, rad=0.07)
    label(cx + 0.30, y + 0.36, title, 8.8, col, "bold", ha="left")
    label(cx + 0.30, y + 0.14, sub, 7.2, "#444444", ha="left")

# AC box under coordination
acx, acy, acw, ach = cx + 0.35, 3.12, cw - 0.70, 0.72
box(acx, acy, acw, ach, "#fdecec", C_AC, 1.5, rad=0.08)
label(acx + acw/2, acy + 0.47, "AC 潮流校核与安全回退", 9.2, C_AC, "bold")
label(acx + acw/2, acy + 0.20, "Newton–Raphson：越限→电压/支路/可再生/任务回退", 6.8, "#7f1d1d")

# ------------------------------------------------------------------ data center
dx, dy, dw, dh = 9.05, 4.30, 3.80, 3.05
box(dx, dy, dw, dh, "#fff7ef", C_COMP, 2.0, rad=0.12)
label(dx + dw/2, dy + dh - 0.27, "数据中心层", 12, C_COMP, "bold")
label(dx + dw/2, dy + dh - 0.56, "DC-N / DC-C / DC-S", 9.2, "#333333")
# racks
for k, (name, xx) in enumerate([("DC-N", dx + 0.35), ("DC-C", dx + 1.40), ("DC-S", dx + 2.45)]):
    box(xx, dy + 1.42, 0.86, 0.85, "white", C_COMP, 1.0, rad=0.05)
    label(xx + 0.43, dy + 2.05, name, 7.8, C_COMP, "bold")
    for j in range(3):
        ax.add_patch(Rectangle((xx + 0.12, dy + 1.55 + j*0.18), 0.62, 0.10,
                               fc="#f4b183", ec="none", zorder=5))
label(dx + dw/2, dy + 1.20, "服务器 · 电池 · 冰蓄冷 · 余热回收", 7.4, "#444444")
label(dx + 0.18, dy + 0.92,
      "批任务：可迁移 / 可延期 / 有截止期\n交互任务：就地服务 / 刚性负荷",
      7.6, "#333333", ha="left", va="top")

# ------------------------------------------------------------------ arrows
# power <-> coordination
arrow(px + pw + 0.03, 6.78, cx - 0.03, 6.78, C_CARBON, 1.8)
tag(4.13, 6.95, "节点碳强度 / 碳预算", C_CARBON)
arrow(cx - 0.03, 6.38, px + pw + 0.03, 6.38, C_POWER, 1.6, rad=0.0)
tag(4.13, 6.21, "机组 / 可再生 / 线路", C_POWER)
arrow(px + pw + 0.03, 4.95, cx - 0.03, 4.95, C_CARBON, 1.6, rad=0.0, ls="--")
tag(4.13, 4.78, "绿电消纳目标", C_CARBON)

# coordination <-> DC
arrow(cx + cw + 0.03, 6.55, dx - 0.03, 6.55, C_COMP, 1.8)
tag(8.78, 6.72, "任务分配 / 服务器计划", C_COMP)
arrow(dx - 0.03, 5.95, cx + cw + 0.03, 5.95, C_COMP, 1.6, ls="--")
tag(8.78, 5.78, "可用算力 / 任务回传", C_COMP)
arrow(dx - 0.03, 4.88, cx + cw + 0.03, 4.88, C_POWER, 1.6)
tag(8.78, 4.71, "站点净负荷", C_POWER)

# AC feedback loop
arrow(acx + acw/2, acy + ach - 0.02, acx + acw/2, cy + 0.03, C_AC, 1.7, rad=0.0)
arrow(cx + 0.55, acy + ach - 0.02, cx + 0.55, cy + 0.03, C_AC, 1.5, rad=0.0, ls="--")
label(cx - 0.10, 3.78, "AC 越限\n回退", 6.3, C_AC, "bold", ha="right")

# DC -> power via coordination (dashed long)
arrow(dx + 0.20, dy - 0.02, px + 2.85, py - 0.02, C_POWER, 1.3, rad=0.18, ls="--")
label(7.8, 3.58, "站点净负荷 / 算力回传参与系统平衡", 6.8, C_POWER)

# ------------------------------------------------------------------ evaluation
ex, ey, ew, eh = 2.10, 1.30, 8.90, 1.25
box(ex, ey, ew, eh, "#f2f2f2", "#595959", 1.5, rad=0.10)
label(ex + ew/2, ey + eh - 0.25, "评价与输出", 10.5, "#333333", "bold")
label(ex + 0.18, ey + 0.58,
      "绿电消纳：弃电量 / 弃电率 / 消纳电量      碳排放：系统排放 / DC 碳责任 / 碳预算状态\n"
      "任务服务：完成率 / SLA / 回退次数          风险：CVaR95 / 极端日          经济性：运行成本",
      7.3, "#333333", ha="left", va="center")
# arrows to evaluation
for x, c in [(px + 1.0, C_POWER), (cx + 1.2, C_COORD), (dx + 1.2, C_COMP)]:
    arrow(x, ey + eh + 0.02, x, ey + eh - 0.02, c, 1.2)
arrow(px + 1.0, py - 0.02, px + 1.0, ey + eh + 0.02, C_POWER, 1.3, rad=0.0, ls="--")
arrow(cx + 1.2, acy - 0.02, cx + 1.2, ey + eh + 0.02, C_COORD, 1.3, rad=0.0, ls="--")
arrow(dx + 1.2, dy - 0.02, dx + 1.2, ey + eh + 0.02, C_COMP, 1.3, rad=0.0, ls="--")

# ------------------------------------------------------------------ data / method tags
label(6.6, 0.92,
      "数据：Alibaba GPU v2020（30 作业）｜ERA5/Open-Meteo（50 日）｜Liu A2｜MATPOWER case14",
      8.2, "#555555")
label(6.6, 0.55,
      "方法：混合整数线性规划 + 碳流追踪（CEF）+ Newton–Raphson 交流潮流校核",
      8.2, "#555555")
label(6.6, 0.22, "注：图中 IEEE 14 节点为示意；A2 仅用于接口验证，主结果基于 50 个 ERA5 日。",
      7.2, "#888888")

# legend
legend_items = [
    Line2D([0], [0], color=C_POWER, lw=2, label="功率/负荷流"),
    Line2D([0], [0], color=C_CARBON, lw=2, label="碳信息流"),
    Line2D([0], [0], color=C_COMP, lw=2, label="算力/任务流"),
    Line2D([0], [0], color=C_AC, lw=2, linestyle="--", label="AC 反馈"),
]
ax.legend(handles=legend_items, loc="lower right", bbox_to_anchor=(0.985, 0.045),
          ncol=2, fontsize=7.2, frameon=True, framealpha=0.95,
          edgecolor="#cccccc")

fig.savefig(OUT, bbox_inches="tight", facecolor="white")
fig.savefig(OUT.with_suffix(".pdf"), bbox_inches="tight", facecolor="white")
print("saved", OUT)
