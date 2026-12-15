# figures_en：期刊级重绘说明（Fig. 1–5，v3）

本目录的 5 张英文图由 `v70_lcc_v4/plot_paper_figs_pro.py` 生成，数据源与旧版完全一致
（`results/paper_final/exp1_main`、`exp2_sensitivity`、`exp3_risk_50d`、`exp4_ieee39`），
只改视觉表达，不改任何数值与坐标范围。最初的旧版备份在 `results/paper_final/figures_en_legacy/`。

## 1. 版式系统

| 项目 | 设定 |
|---|---|
| 画布 | 17.5 cm 双栏宽；Fig.1/2 ≈ 13 cm 高，Fig.3 ≈ 14.5 cm，Fig.4 ≈ 8 cm，Fig.5 ≈ 10 cm |
| 字体 | **Times New Roman（新罗马）**；面板标签 **`(a)` 粗体 8.4 pt + 标题常规 8 pt**；坐标标签 7.8 pt；刻度 7.4 pt；注释 6.1–6.6 pt；数学/上下标（tCO₂、→、×）由 mathtext 的 STIX 提供、视觉同为 Times 系 |
| 坐标轴 | 只保留左/下边框（0.6 pt，`#333`），刻度朝外，水平浅网格 `#EDEDED`，数据线在下、网格在上之下 |
| 线条 | 1.5 pt；marker 3–3.8（M1 ○ / M3 □ / M4 △），近似重合的曲线靠 marker 位置区分 |
| 图例 | 只在没有更优方案时出现：无边框、2–3 条、短键 `M1…M4`，放在真正的空白区 |
| 数字标注 | 每面板最多一处小号灰字；曲线端点用**直接标注**（end label），不再拉满图例框 |

配色：**每个模式一对色** —— 参考图里的浅色做填充（柱、箱、面积带），同色相压深一档做线与描边，
保证浅色区域柔和、1.5 pt 线条在白底上仍然清楚。

| 模式 | 语义 | 浅色填充 | 中调（线/描边） | 参考来源 |
|---|---|---|---|---|
| M1 fixed-task | 基准（弱化） | `#E4E7EA` | `#6C7885` | 参考图 2 暖灰 `#989594` / `#E9E9E9` |
| M2 no-carbon | 消融 | `#FFD3B8` | `#CF7635` | 参考图 2 杏桃 `#FFD0B4` |
| M3 no-AC-feedback | 消融 | `#CFE3BC` | `#4A8B3F` | 参考图 2 草绿 `#D1E5BF` / `#8DC978` |
| M4 linked（本文方法） | 唯一高饱和 | `#C6DDF7` | `#1C7AC6` | 参考图 2 天蓝 `#CDE3FE` / `#4EB5FF` |
| M5 risk-aware | 扩展 | `#B2DCCE` | `#2B8B77` | 参考图 1 薄荷 `#B1DDCA` / `#7EC6A7` |

M3 与 M5 从不同框（Fig.2/3/5 只有 M3，Fig.4 只有 M5），所以可以共用绿色系；
真正同框的组合靠色相、明度、marker 形状三重区分。参考图里没有红，故不再用红色代表“本文方法”，
改用唯一的高饱和天蓝 M4 来吸引视线。

## 2. 结构性改动（不只是换色）

- **Fig.1(a) 断轴**：DC 负荷（20–63 MW）与风光（90–140 MW）同单位、量级差 3 倍，原来挤在一个坐标里
  中间留出一大片空白。现在用共 x 轴的上下两段（左轴带断轴标记）：上段画“可用风光 + 两个模式的消纳”，
  下段画 DC 负荷，空白被彻底消除。
- **Fig.1(b)(d)、Fig.2(a)**：曲线改为**端点直接标注** `M1/M4`、`M3/M4`，去掉图例框；
  Fig.1(b) 的减弃电区间用浅蓝填充，右上角只留一行日总量。
- **Fig.2(b)(d)、Fig.3(c)**：柱/热图统一“浅填充 + 黑色细描边”（Fig.2 的柱用 `#111` 0.7 pt 描边，柱宽收到 0.26、
  组内留 0.045 间隙；数值标签移到柱顶并加白色底衬，避免压住 100% 参考线），热图加白色细格线；Fig.3(c) 色阶改为
  天蓝顺序色阶，与 M4 同色系。
- **Fig.4**：箱线图 = 浅色箱体 + 同色描边 + 半透明散点（n = 50）+ 黑色 CVaR95 菱形；
  面板标题收短为 Emissions / Cost / Curtailment，解释压到一行图脚注。
- **Fig.5 改为四联哑铃图**：原先把跨 4 个数量级的弃电/耗时画成对数柱状图（柱高会误导），
  现在每个面板是“常规日 → 拥堵日”的哑铃（空心圆 = BASE，实心圆 = STRESS），横轴一条线看变化，
  数值直接标在端点上下，2 个数量级的差异一眼能看出方向。
- **图内总标题全部移除**（交给正文 caption），只保留 `(a)–(d)` 面板标签。

## 3. 复现

```powershell
# 推荐（matplotlib >= 3.7，图例在图顶）
& D:\Anaconda\envs\v11\python.exe -m v70_lcc_v4.plot_paper_figs_pro

# 仓库固定的解释器（matplotlib 3.5.x）同样可运行，图例自动回退到图底
& D:\Anaconda\python.exe -m v70_lcc_v4.plot_paper_figs_pro

# 带 QA 门禁（文本重叠/越界/中文字符残留 → 非 0 退出）
& D:\Anaconda\envs\v11\python.exe -m v70_lcc_v4.plot_paper_figs_pro --verify
```

脚本只读 `exp1–exp4` 的 CSV/JSON，不改表格；`qa_report.json` 的 `tables` 段沿用原内容，
只更新 `figures` 段并追加 `style` 元数据。当前状态：5 张图 `overlaps=0 / outside=0 / cjk=0`，全部 `ok=true`。

## 4. 文件

| 文件 | 说明 |
|---|---|
| `fig1_ieee14_regular.png/.pdf` … `fig5_ieee39.png/.pdf` | 17.5 cm 宽、600 dpi RGB PNG + 矢量 PDF（Times New Roman 已嵌入，无替代字体） |
| `qa_report.json` | 图/表 QA 报告（figures 段已更新） |
| `../figures_en_legacy/` | 最初旧版原图备份（10 个文件） |

调色与版式都集中在脚本顶部：`FILLS` / `ACCENT` 改颜色，`set_style()` 改字号与线宽，
`panel_tag()` 改面板标签样式，`fig5_ieee39()` 里 `panels` 列表决定四个指标。

## 5. 后续

- `paper/manuscript_en.docx` 里嵌入的仍是旧 PNG，需要时重跑 `paper/build_docx_en.py`。
- 中文版 `results/paper_final/figures/` 未变动；如需同款，可直接复用本模块的 `set_style()` 与色板。


## 6. Mechanism figures fig6 / fig7（口径与配色一致）

ig6_dc_spatiotemporal_dispatch 与 ig7_nodal_carbon_migration 由
70_lcc_v4/export_computing_details.py 生成，复用同一套 FILLS / ACCENT 色板与
Times New Roman 排版：

| 图元 | 颜色 | 说明 |
|---|---|---|
| M1 序列 | #6C7885（M1 accent） | 批任务负荷、活跃服务器，虚线 + 圆点 |
| M4 序列 | #1C7AC6（M4 accent） | 净购电、批任务负荷、活跃服务器、迁移箭头 |
| 迁移/填充 | #C6DDF7（M4 fill） | 净迁入能量柱、节点圆、箭头 |
| 电池充电 | #FFD3B8 / #CF7635（M2 对） | 图中不出现 M2，借用该色对表示储能设备 |
| 冰蓄冷制冰 | #B2DCCE / #2B8B77（M5 对） | 同上，借用 M5 对表示冰蓄冷 |
| 参考线/注释 | #5F5F5F（MUTED） | PUE×计算负荷包络、脚注 |
| 热图 | CMAP_SEQ（与 Fig.3(c) 同一色阶） | 节点碳强度、站点碳责任 |

电池与冰蓄冷使用本图不出现的两个模式色对，因此整卷六张图仍只有 5 组色相，
读者不会在同一面板内混淆模式与设备；图例里直接标注设备名。
