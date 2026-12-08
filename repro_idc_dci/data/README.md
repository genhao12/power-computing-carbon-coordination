# 数据来源与可追溯性

本目录里的每一份数据都能追溯到论文原始材料。**没有一份是从别处拷来的数值结果**。

---

## `raw/` —— 原始证据（只读）

| 路径 | 内容 | 用途 |
|---|---|---|
| `supplementary/mmc1.pdf` | 期刊补充材料，9 页 | 附录 A（Fig. A1/A2/A3）、附录 B（Fig. B1）、附录 C（Fig. C1-C7） |
| `supplementary/mmc1.docx` | 补充材料的 Word 原件 | 11 张 EMF 矢量图的容器（`word/media/image*.emf`） |
| `supplementary/paper_main.pdf` | 论文正文 | 表 1-7 与 Fig. 5-19 的出处 |
| `supp_emf/*.emf` | 从 `mmc1.docx` 抽出的 11 张矢量图 | 数字化取数的第一手输入 |
| `supp_pdf/*.pdf` | 上面 11 张 EMF 经 LibreOffice 转成的矢量 PDF | `fitz.get_drawings()` 直接读取折线顶点坐标与刻度文字 |
| `supp_svg/*.svg` | 同上转出的 SVG | 交叉核对用 |
| `supp_pages/*.png` | 补充材料 9 页的页面渲染图 | 人工核对图题、图例、坐标轴 |
| `main_pages/page10-14*.png` | 论文正文第 10-14 页渲染图 | 人工核对表 6/表 7/Fig. 5-19 |
| `case14.m` | MATPOWER 标准算例 | IEEE 14 节点全部电气参数（bus/gen/branch） |

**关于 `mmc1` 就是本文补充材料的确认：** 页 1 上就是 Fig. A1（三种负荷类型的标幺曲线）、
Fig. A2（辐照度 + 风速）、Fig. A3（请求到达率），与正文 §4.1 的描述、图号、坐标轴
完全对应；页 2-9 是 Fig. B1 与 Fig. C1-C7，也都能与正文的引用一一对上。
`data/README.md` 里提到的所有数值校验（例如 Fig. A1 精确落在 8 个台阶值上）
只有在该图确实是本文附录时才能成立。

---

## `processed/digitized/` —— 数字化结果（模型输入）

由 `scripts/digitize_supplementary.py` 生成。**已提交，正常复现无需重跑**
（重跑需要 LibreOffice）。

### `figA1_load_type_profiles.csv`

Fig. A1 的三条负荷类型标幺曲线，24 行。

| 列 | 含义 | 校验 |
|---|---|---|
| `Resident` | 居民负荷标幺值 | 全部落在 {0.4, 0.7, 1.0} + 少量 {0.8} |
| `Commerce` | 商业负荷 | {0.2, 0.6, 0.8, 0.9, 1.0} |
| `Industry` | 工业负荷 | {0.8, 1.0} |

**自检证据（这是数字化正确性的最强证据）：** Fig. A1 是作者从一组台阶值画出来的，
数字化后所有点与这组台阶的偏差 **< 5e-3**（见
`tests/test_digitized_data.py::test_figA1_snaps_to_author_step_values`）。
如果像素→数据映射有任何缩放错误，这些点绝不会同时落在 8 个离散值上。

### `figA2_solar_wind.csv`

Fig. A2 的 5 个 IDC 所在站点的太阳辐照度（kW/m²）、PV 电站辐照度、以及风速（m/s），24 行。

| 校验 | 结果 |
|---|---|
| 夜间（1-5 时、21-24 时）辐照度 ≈ 0 | ✓（< 0.05 kW/m²） |
| 辐照度峰值时刻 | 13-15 时（太阳正午） |
| 辐照度峰值 | 0.9 ~ 1.6 kW/m²（物理上界 ~1.2，含少量数字化过冲） |
| 风速范围 | 4.58 ~ 19.52 m/s |

### `figA3_data_requests.csv`

Fig. A3 的 5 个 IDC 的请求到达率，**单位 10⁷ 请求/小时**，24 行 × 10 列
（`interactive_IDC n` 与 `batch_IDC n`）。

| 校验 | 结果 |
|---|---|
| interactive : batch ≈ 7 : 3 | ✓（正文 §4.1 明确"7:3 划分"） |
| 5 个 IDC 的量级差异 | 日总量 1.43e8 ~ 2.69e8（比值 1.9） |
| 峰值位置 | IDC5 在 14 时 4.12e7（interactive），与 Fig. A3 紫线峰值一致 |

### `figure_meta.json`

数字化过程的元数据：每张图的坐标轴像素范围、y 轴 10 的指数（Fig. A3 轴标签上标为
`10^7`，实测字号 5.51 pt，另一处 8.02 pt，据此确认指数不是 10^8）、
以及每张图识别到的曲线条数与颜色。

---

## 数字化方法（为什么可信）

1. `soffice --headless --convert-to pdf` 把 EMF 转成**矢量** PDF；
2. `PyMuPDF.get_drawings()` 取到每一条折线的**精确顶点坐标**（不是像素采样）；
3. 用图中刻度线的位置建立像素→数据映射；
4. y 轴科学计数法的指数通过**上标字号**判定（这是唯一靠得住的办法，
   因为 `get_text()` 会把 `10^7` 读成 `107`）。

第 2 步是关键：矢量折线的顶点就是作者画图时用的数据点，
**数字化误差只剩"刻度线的像素定位"这一项**，远小于位图逐像素扫描。

---

## 外部依赖的离线副本

| 项 | 说明 |
|---|---|
| IEEE 14 节点数据 | `raw/case14.m`，MATPOWER 6.0 标准算例，20 条支路 / 14 节点 / 5 台机组的全部参数 |
| 论文表格数值 | 从论文页面渲染图逐项录入，已与表内恒等式交叉校验（见 `docs/03_unit_reconciliation.md` §4） |

---

## 运行期产物（可删除重建）

| 路径 | 内容 |
|---|---|
| `results/runs/case_arrays.npz` | 8 个 Case × 全部决策变量（p_grid / p_dc / soc / n_srv / u_in / …） |
| `results/runs/cases.json` | 指标 + 每一次迭代的 `(Δe, 成本, 碳)` |
| `results/tables/` | 表 6/7 复现值、与论文的对比、4 组敏感性的原始数据 |
| `results/figures/` | Fig. 5-19 |
