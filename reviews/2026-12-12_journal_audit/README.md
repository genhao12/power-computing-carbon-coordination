# 六角色审查记录与复算说明

[审稿报告](review.md)　·　[交互阅读版](review.html)　·　[核心数字](findings.json)　·　[逐日效果](daily.csv)　·　[单位纠偏后的逐项核算](probe_jobs.csv)

本目录记录 2026 年 12 月 12 日对 `paper_5dc_controlled` S 组稿件的审查。结论为暂缓投稿。所有诊断输出与原研究分别存放。报告中的各项反事实处理不可累加为一版“更正后结果”。

## 本轮分工及动态交接

采用项目 [.codex/agents](../../.codex/agents) 定义的六个角色，由当前会话调度。未再次调用外部 CLI 团队脚本，目录内的工作记录为本轮归纳。早先 [审查目录](../2026-12-12_5dc) 保持原状。本轮复制其中 [作业核对脚本](jobs.py) 与 [交流重放脚本](replay.py) 并重新执行，其余脚本、报告及证据表均在本目录生成。

| 角色 | 本轮核查与交接 | 证据 |
|---|---|---|
| coordinator 统筹 | 锁定 S 组与三条证伪命题，后续提出同母线替代、初值一致性和按策略拆解联合门槛 | [常规与收紧逐时替代](main_bus8.csv)、[筛选](service_gates.csv) |
| experiment 实验 | 核对样本形成和规模基准，查出 GPU 能量量纲、Risk 标定重叠和扫描状态混计 | [逐项换算](energy_units.csv)、[规模基准](scale_reference.csv)、[前沿状态](frontier_check.csv) |
| workload 算力 | 独立核对能量、任务速率、站点、等待和迁移，提出微小任务反例 | [作业核算](jobs.csv)、[跨度](short_spans.csv)、[试算核对](probe_jobs.csv) |
| grid_carbon 电网碳 | 检查补正与无功、首轮反馈、碳信号与六站，重求极端日并定位 14 支路 | [五站](ac_replay.csv)、[六站](replay39.csv)、[首次候选](first_candidates.csv)、[日前碳流](cef.csv) |
| publication 论文 | 收到量纲、反馈、时序和等待证据后，核对四图、摘要、表格、Word 和自动生成脚本 | [报告第三、四节](review.md)、[Word 预览](../../results/controlled_5dc/word_qa) |
| verifier 独立验收 | 以独立前后向递推复算替代，重放一个小时。定向复查纠偏后逐任务与汇总冲突，并回查报告 | [替代输出](dispatch_checks.csv)、[单时复核](supplement.json)、[纠偏轨迹](probe/weather) |

验证顺序为统筹先划定输入，三个领域专家并行，随后论文综合和独立数值验收。发现 1000 倍错误后追加三日试算，验收者追到零执行与迁移账差。共址反例出现后将单母线和三母线分别复算，避免错配 10/4 和 10/3 两套筛选结果。发布结论由审查者按证据统一裁定。

## 固定输入与复现

所有相对路径均从项目根目录解释。使用本机 Python 3.9.13、NumPy 1.24.4、SciPy 1.11.4、Pandas 2.3.3、gurobipy 10.0.1。求解需有效许可证。生成阅读版另用 Markdown 3.3.4 和 BeautifulSoup。原理与边界见[论文包说明](../../paper_5dc_controlled/README.md)。本机存在 numexpr、bottleneck 版本警告和部分绘图弃用提示，详见[测试输出](tests.log)。

在同一工作区、保留论文清单、原始时序表、气象缓存和任务样本下执行。以下命令会更新本目录的复核输出及试算副本，原稿、原计算目录和生产代码不作为写入目标。若只核对旧尺度的核心数字，运行前三个 Python 脚本即可。

```powershell
$d = "reviews/2026-12-12_journal_audit"
$py = "D:/Anaconda/python.exe"
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONUTF8 = "1"
foreach ($key in "OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","NUMEXPR_NUM_THREADS") {
    [Environment]::SetEnvironmentVariable($key, "1", "Process")
}
& $py "$d/replay.py"
& $py "$d/jobs.py"
& $py "$d/audit_core.py"
& $py "$d/probe.py"
& $py "$d/mechanisms.py"
& $py "$d/grid_checks.py"
& $py -m pytest -p no:cacheprovider v70_lcc_v4/tests research_team/tests -q
& $py "$d/render.py"
& $py "$d/verify_review.py"
```

- [replay.py](replay.py) 在更正时段使用记录的电压给定。未更正时段尝试项目的电压设定序列，匹配收敛后的机组出力、极值电压和最大支路负载率。由该解读取无功。可匹配的潮流解不保证唯一，复算调用原项目引擎。
- [jobs.py](jobs.py) 从 S0 输入、任务事件和站点逐时账重建工作量、能量和等待，并另核六站 P 与爬坡。15,060 为跨方案重复计算的作业实例数。
- [audit_core.py](audit_core.py) 校验 30 项清单及三项日汇总，叠加 5904 条出力更正。原发布表、母线 8、三母线的列分别无前缀、带 `bus8_`、带 `three_`。逐时充放重叠要求两方向均大于 10⁻⁶ MW。分组为 `group, case, treatment`，部分导出使用 `arm` 对应 `treatment`，时段从 0 编号。
- 单母线逐时下降量为 min(可降机组出力, 该母线弃电)。三母线核对 W1/G3、W2/G5、PV2/G4。令 L(t) = max(Pmin, P(t) − 该场弃电功率)，P′(t) = maxᵤ [L(u) − r × abs(t − u)]，r 为机组 MW/h 限额。逐时等量增发风光，检查净注入、上下限及日内相邻爬坡。首时段初值另列，原无功冲突不因替代消失。两个诊断均不受原反馈临时上界约束。成本按原曲线差额重算，排放按发电因子重算，未重新核定站点绿电归属。
- [probe.py](probe.py) 在独立进程中临时指定输出到 `probe/`。合成常规日按原口径重求，三天只调整任务电量。保留 [原始试算](probe.csv) 中的审计失败和对应目录的 error.txt，不据失败行计算策略收益。此脚本逐例捕获异常，返回码为零并不代表每例通过。
- [mechanisms.py](mechanisms.py) 逐 ID 复核试算，检查规模基准、估计时钟、跨度及备用样本，固定存档的 S4 日前末轮出力诊断碳流残差。将损耗预留作为母线 1 的虚拟负荷仅为了与日前平衡口径一致，不能当作真实交流损耗。
- [grid_checks.py](grid_checks.py) 重放六站 288 个时段，按原尺度重求 2023-05-22、2023-07-19 的 S0 与 S4，截获每小时首个可行日内解，重算反馈建议并与档案比较。此文件内的诊断与单位纠偏试算属于不同实验。
- [findings.json](findings.json) 与 [supplement.json](supplement.json) 分别保存核心和补充检查。重抽样针对日期排序后的 50 个配对差，NumPy default_rng(2026)，重抽 50,000 次。改进门槛为弃电减少严格大于所选阈值，成本与系统排放比较容差均为 10⁻⁶。未为任何额外门槛赋予行业标准含义。

## 阅读和复核

[报告核对脚本](verify_review.py)检查 30 项稿件清单、16 项来源指纹、链接和核心读数。本轮执行通过。交互阅读版另经宽屏和窄屏浏览器测试，三种口径依次显示 27/13、10/4、10/3 天，放大和逐日取值功能已核对。脚本中的期望值对应本次快照，研究修订后不能直接沿用这些数值验收新结论。

[review.html](review.html) 内嵌图表、审稿正文和计算摘要，无外部脚本或字体依赖。相对证据链接需保留工作区目录结构。复算依赖存档数据与代码，[sources.csv](sources.csv) 是关键源文件与数据指纹，不是完整研究归档。[review.md](review.md) 可直接在编辑器检索。审查资料不包含可替代原作者数据和代码发布的独立实验环境。
