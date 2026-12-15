# -*- coding: utf-8 -*-
"""Clean system architecture diagram (v2)."""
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

C_POWER, C_COMP, C_CARBON, C_AC = "#1f4e79", "#c55a11", "#548235", "#c00000"
C_COORD, C_BG = "#2f5597", "#f7f9fc"

fig, ax = plt.subplots(figsize=(14.5, 8.6), dpi=300)
ax.set_xlim(0, 14.5); ax.set_ylim(0, 8.6); ax.axis("off")


def box(x, y, w, h, fc, ec, lw=1.4, rad=0.10, z=2):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle=f"round,pad=0.02,rounding_size={rad}",
                                fc=fc, ec=ec, lw=lw, zorder=z))


def txt(x, y, s, size=9, color="#222", weight="normal", ha="center", va="center", z=5):
    ax.text(x, y, s, fontsize=size, color=color, weight=weight,
            ha=ha, va=va, zorder=z, linespacing=1.35)


def arr(x1, y1, x2, y2, c, lw=1.6, rad=0, ls="-"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>",
                                 mutation_scale=14, lw=lw, color=c,
                                 connectionstyle=f"arc3,rad={rad}",
                                 linestyle=ls, zorder=4))


def flow_label(x, y, s, c, size=6.8):
    ax.text(x, y, s, fontsize=size, color=c, ha="center", va="center",
            zorder=6, linespacing=1.2,
            bbox=dict(boxstyle="round,pad=0.18", fc="white", ec=c, lw=0.7, alpha=0.95))


# title
txt(7.25, 8.32, "支撑绿电消纳的数据中心电—算—碳协同联动机制架构", 17, "#17365d", "bold")
txt(7.25, 7.98, "算力灵活性 · 节点碳信号 · 系统碳预算 · 交流潮流反馈", 10.2, "#555")

# power
px, py, pw, ph = 0.35, 4.25, 3.25, 3.30
box(px, py, pw, ph, C_BG, C_POWER, 2.0)
txt(px+pw/2, py+ph-0.28, "电力系统层", 12, C_POWER, "bold")
txt(px+pw/2, py+ph-0.60, "IEEE 14 节点交流网络", 9.4, "#333")
txt(px+0.18, py+ph-0.94,
    "火电 G1–G5 · 风电 W1/W2\n光伏 PV1/PV2 · 负荷/线路", 7.8, "#333", ha="left", va="top")

nodes = {"G1": (0.85, 5.05), "G2": (1.40, 5.55), "G3": (2.05, 5.20),
         "B4": (2.55, 4.78), "B6": (1.65, 4.70), "B9": (2.95, 5.45),
         "B13": (2.20, 5.95), "W1": (0.65, 5.95), "PV1": (3.15, 4.55)}
edges = [("G1","B4"),("G2","B6"),("G3","B9"),("W1","B4"),("PV1","B13"),
         ("B4","B6"),("B4","B9"),("B6","B13"),("B9","B13")]
for a, b in edges:
    ax.plot([nodes[a][0], nodes[b][0]], [nodes[a][1], nodes[b][1]],
            color="#8faadc", lw=1.0, zorder=3)
for name, (x, y) in nodes.items():
    fc = "#dbe5f1" if name.startswith("G") else ("#e2f0d9" if name.startswith("W") else
                                                ("#fff2cc" if name.startswith("PV") else "white"))
    ec = C_POWER if not name.startswith(("W","PV")) else (C_CARBON if name.startswith("W") else "#bf9000")
    ax.add_patch(Circle((x, y), 0.085, fc=fc, ec=ec, lw=1.0, zorder=4))
    txt(x, y, name, 6.0, "#333")
txt(1.82, 4.48, "IEEE 14 节点示意", 6.3, "#777")

# coordination
cx, cy, cw, ch = 4.55, 4.25, 4.00, 3.30
box(cx, cy, cw, ch, "#eef3fa", C_COORD, 2.0)
txt(cx+cw/2, cy+ch-0.28, "电—算—碳协同调度层", 12, C_COORD, "bold")
txt(cx+cw/2, cy+ch-0.57, "统一运行入口 · 滚动 MILP", 8.4, "#555")

for i, (title, sub, col) in enumerate([
        ("日前—日内滚动优化", "机组 / 储能 / 任务迁移与延期", C_COORD),
        ("节点碳信号与碳预算", "CEF 节点碳强度 · Cap=(1−β)Eref", C_CARBON),
        ("算力回传与绿电消纳", "任务回传 · 可再生消纳 · 弃电最小", C_COMP)]):
    y = cy + ch - 1.52 - i*0.72
    box(cx+0.18, y, cw-0.36, 0.56, "white", col, 1.2, rad=0.07)
    txt(cx+0.30, y+0.36, title, 8.7, col, "bold", ha="left")
    txt(cx+0.30, y+0.14, sub, 7.0, "#444", ha="left")

# AC
acx, acy, acw, ach = cx+0.38, 3.02, cw-0.76, 0.73
box(acx, acy, acw, ach, "#fdecec", C_AC, 1.5, rad=0.08)
txt(acx+acw/2, acy+0.48, "AC 潮流校核与安全回退", 9.0, C_AC, "bold")
txt(acx+acw/2, acy+0.20, "Newton–Raphson：越限→电压/支路/可再生/任务回退", 6.5, "#7f1d1d")
arr(acx+acw/2, acy+ach, acx+acw/2, cy, C_AC, 1.6)
arr(cx+0.55, acy+ach, cx+0.55, cy, C_AC, 1.3, ls="--")
txt(cx-0.12, 3.38, "AC 越限\n回退", 6.0, C_AC, "bold", ha="right")

# data centers
dx, dy, dw, dh = 9.55, 4.25, 3.95, 3.30
box(dx, dy, dw, dh, "#fff7ef", C_COMP, 2.0)
txt(dx+dw/2, dy+dh-0.28, "数据中心层", 12, C_COMP, "bold")
txt(dx+dw/2, dy+dh-0.58, "DC-N / DC-C / DC-S", 9.2, "#333")
for name, xx in [("DC-N", dx+0.40), ("DC-C", dx+1.48), ("DC-S", dx+2.56)]:
    box(xx, dy+1.45, 0.86, 0.85, "white", C_COMP, 1.0, rad=0.05)
    txt(xx+0.43, dy+2.08, name, 7.6, C_COMP, "bold")
    for j in range(3):
        ax.add_patch(Rectangle((xx+0.12, dy+1.58+j*0.18), 0.62, 0.10,
                               fc="#f4b183", ec="none", zorder=5))
txt(dx+dw/2, dy+1.22, "服务器 · 电池 · 冰蓄冷 · 余热回收", 7.2, "#444")
txt(dx+0.18, dy+0.94, "批任务：可迁移 / 可延期 / 有截止期\n交互任务：就地服务 / 刚性负荷",
    7.4, "#333", ha="left", va="top")

# arrows + labels in gaps
arr(px+pw, 6.82, cx, 6.82, C_CARBON, 1.8)
flow_label(4.08, 6.97, "节点碳强度/碳预算", C_CARBON, 6.4)
arr(cx, 6.35, px+pw, 6.35, C_POWER, 1.6)
flow_label(4.08, 6.20, "机组/可再生/线路", C_POWER, 6.4)
arr(px+pw, 5.02, cx, 5.02, C_CARBON, 1.5, ls="--")
flow_label(4.08, 4.87, "绿电消纳目标", C_CARBON, 6.4)

arr(cx+cw, 6.62, dx, 6.62, C_COMP, 1.8)
flow_label(9.02, 6.77, "任务分配/服务器计划", C_COMP, 6.3)
arr(dx, 6.12, cx+cw, 6.12, C_COMP, 1.6, ls="--")
flow_label(9.02, 5.97, "可用算力/任务回传", C_COMP, 6.3)
arr(dx, 5.05, cx+cw, 5.05, C_POWER, 1.5)
flow_label(9.02, 4.90, "站点净负荷", C_POWER, 6.3)

# evaluation
ex, ey, ew, eh = 2.25, 1.30, 9.55, 1.22
box(ex, ey, ew, eh, "#f2f2f2", "#595959", 1.5)
txt(ex+ew/2, ey+eh-0.25, "评价与输出", 10.2, "#333", "bold")
txt(ex+0.18, ey+0.58,
    "绿电消纳：弃电量 / 弃电率 / 消纳电量      碳排放：系统排放 / DC 碳责任 / 碳预算状态\n"
    "任务服务：完成率 / SLA / 回退次数          风险：CVaR95 / 极端日          经济性：运行成本",
    7.1, "#333", ha="left", va="center")
for x, c in [(px+1.1, C_POWER), (acx+acw/2, C_AC), (dx+1.2, C_COMP)]:
    arr(x, ey+eh+0.02, x, ey+eh-0.02, c, 1.2)
arr(px+1.1, py, px+1.1, ey+eh, C_POWER, 1.2, ls="--")
arr(acx+acw/2, acy, acx+acw/2, ey+eh, C_AC, 1.2, ls="--")
arr(dx+1.2, dy, dx+1.2, ey+eh, C_COMP, 1.2, ls="--")

# data/method
txt(7.25, 0.92, "数据：Alibaba GPU v2020（30 作业）｜ERA5/Open-Meteo（50 日）｜Liu A2｜MATPOWER case14", 8.0, "#555")
txt(7.25, 0.55, "方法：混合整数线性规划 + 碳流追踪（CEF）+ Newton–Raphson 交流潮流校核", 8.0, "#555")
txt(7.25, 0.22, "注：IEEE 14 节点为示意；A2 仅用于接口验证，主结果基于 50 个 ERA5 日。", 7.0, "#888")

legend_items = [Line2D([0],[0], color=C_POWER, lw=2, label="功率/负荷流"),
                Line2D([0],[0], color=C_CARBON, lw=2, label="碳信息流"),
                Line2D([0],[0], color=C_COMP, lw=2, label="算力/任务流"),
                Line2D([0],[0], color=C_AC, lw=2, linestyle="--", label="AC 反馈")]
ax.legend(handles=legend_items, loc="lower left", bbox_to_anchor=(0.02, 0.01),
          ncol=4, fontsize=7.0, frameon=True, framealpha=.95, edgecolor="#ccc")

fig.savefig(OUT, bbox_inches="tight", facecolor="white")
fig.savefig(OUT.with_suffix(".pdf"), bbox_inches="tight", facecolor="white")
print("saved", OUT)
