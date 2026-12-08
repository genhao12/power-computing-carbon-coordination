# 确定性证据

`run_a.json` 与 `run_b.json` 是两次**完全独立**的 `python -m bt_dro.run_all --stage all`
运行结果快照（同一台机器、同一环境、清理进程后重跑）。

对比结论：7 个案例目标值逐位一致（max |Δobjective| = 0.00e+00），
SAC 训练后的服务器配置、Shapley 分摊、ρ 扫描结果均完全一致。

- `run_a.json`：第一次运行
- `run_b.json`：第二次运行

`python -m bt_dro.verify` 会自动读取 `run_a.json` 并与当前 `results.json`
比较，输出"两次独立运行一致"的检查项。若删除本目录，该检查项会被跳过，
其余检查不受影响。
