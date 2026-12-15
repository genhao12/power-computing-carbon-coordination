# 六角色研究团队

在仓库根目录运行 PowerShell 脚本。项目使用本机 Codex CLI 的登录状态，所有角色固定为 `gpt-6.3-astra`。每次真实调用都会使用模型额度。默认的数值求解、数据表和论文生成流程不调用团队。

```powershell
# 按需分工。只检查算力服务时可以跳过实验、电网和写作角色
.\run_research_team.ps1 -Case main/regular -Task "核对 S0、S4 的 P95 等待时间及变化"

# 读入论文及配套表格，检查同一结论在两种线路条件下能否成立
.\run_research_team.ps1 -Study -Case main/congested -Task "检查消纳、减排和服务质量的权衡，给出表格依据"

# 六角色只读实测，使用五站常规日的两张真实数据表
.\run_research_team.ps1 -Smoke

# 从已有实验恢复，重新校验、生成论文材料，然后执行六角色审阅
.\run_controlled_5dc.ps1 -Reuse -TeamReview
```

## 分工和交接

[项目配置](../.codex/config.toml) 和 [角色定义](../.codex/agents) 同时供 Codex 项目会话与本地调度器使用。工作区之外的配置、旧团队存档和求解器均保持原样。

| 角色 | 工作内容 | 触发时机 |
|---|---|---|
| [coordinator](../.codex/agents/coordinator.toml) | 明确任务目标、分工和验收条件 | 每次启动 |
| [experiment](../.codex/agents/experiment.toml) | 核对算例、配对输入、求解状态和样本分母 | 实验和复现任务 |
| [workload](../.codex/agents/workload.toml) | 核对任务量、迁移、排班和服务损失 | 算力服务任务 |
| [grid_carbon](../.codex/agents/grid_carbon.toml) | 核对潮流、消纳、成本与碳核算 | 电网或碳核算任务 |
| [publication](../.codex/agents/publication.toml) | 依据已有证据写稿、制图或综合结论 | 选中时等待领域专家完成 |
| [verifier](../.codex/agents/verifier.toml) | 独立核算、验收或明确指出需修正的内容 | 每次交付之前 |

统筹按任务选择一至四名专家。只读模式下，前三位领域专家可并发执行，`-Workers` 控制同时运行的数量，范围为 1 至 3。加 `-AllRoles` 可要求所有角色参与。验收人可将任务退回给本轮已经参与的指定专家一次。修正后，如果写作角色参与了本轮，调度器会让它更新综合结果，再次独立验收。

默认只读。用户明确要求修改项目时，可在任务中限定文件范围并加 `-Apply`。此时领域专家与写作角色使用工作区写入权限，逐个执行，统筹和验收人保持只读。上游失败将中止交付，已完成的文件修改会保留。每次调用默认限时 600 秒，可用 `-TimeoutSeconds` 设置。所有角色通过各自的临时 Codex 会话执行，禁止递归调度。型号不符、模型不可用、返回无效、超时或验收未通过都会报错，调度器不会切换模型。

## 证据与验收

- `-Case` 接受 `group/case`，例如 `main/regular`、`weather/2023-04-10` 或 `line/p80_l80`。调度器校验 [论文清单](../paper_5dc_controlled/manifest.json) 后，从 summary.csv 选取该算例的核心字段，从 power_pairs.csv 选取对应配对记录。缺少配对记录不能当作零收益。
- `-Study` 另附研究稿、原始审计与出力复核摘要、配对统计、风险、分项贡献和六站扩展表。只读任务结束时再次核验输入。该方式不依赖子会话启动本地命令。未附带的材料仍需要子会话有相应的文件访问能力。
- `-Smoke` 固定使用 `main/regular`，验收程序用 S4 减 S0 的原始数值复算弃电和排放差，检查批任务电量及等待时间。该测试不启动 Gurobi。
- 每次运行在 `results/research_team/<时间和随机编号>/` 写入 `run.json`，记录分工、输入摘要、实际启动模型、会话标识、权限、时间、退回轮次及结果。只有通过验收后才生成 `report.md`。失败时先看 `run.json` 的 `error` 及失败角色的反馈。输出默认不纳入 Git。

## 环境与离线测试

Windows 入口默认使用 `D:\Anaconda\python.exe`，可用 `-Python` 覆盖。需要 Python 3.9 或更高版本，Python 3.11 之前另需 tomli。真实调用需在 PATH 中提供已登录的 `codex.exe`，并能使用 GPT-6.3 Astra。非 Windows 环境可在仓库根目录通过 `python -m research_team --help` 查看同等参数。

```powershell
& D:\Anaconda\python.exe -m pytest research_team/tests -q
```

上述测试使用模拟会话和临时数据，覆盖调度、权限、异常和数值校验。原项目的回归测试仍由 `python -m pytest v70_lcc_v4/tests -q` 执行。
