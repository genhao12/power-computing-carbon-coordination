"""Run a scoped research team or a read-only six-session acceptance test."""
import argparse
import json
import math
import re
import sys
import uuid
from datetime import datetime

from .codex import ROOT, TeamError
from .workflow import Team
from .evidence import snapshot

SMOKE = """只读核查 paper_5dc_controlled/tables 下的五站常规日 main/regular，限 S0 和 S4。
experiment 从 summary.csv 列出两组 curtailment_mwh 原值，保留两位小数。
workload 从同表列出 batch_executed_mwh（四位小数）及 p95_start_wait_h。
grid_carbon 从 power_pairs.csv 列出 S4 减 S0 的弃电及系统排放差，保留两位小数和负号。
publication 依据上游写两句研究结论，保留这两个带符号差值及单位。verifier 独立核对表中差值并在答复中列出。
每人使用简短中文，evidence 给出相对路径。统筹只分工。专家和验收人将收到调度器按文件哈希校验的 source_records 原始行，
可直接按这些行核算，验收人独立用两表交叉验证。无需调用工具或另行读取文件，不改文件，不运行求解或测试。"""


def smoke_check(reports, feedback, sources):
    base = "paper_5dc_controlled/tables/"
    pair = {
        r["treatment"]: r for r in sources[base + "summary.csv"]["rows"] if r["eligible"] == "True"
    }
    measured = sources[base + "power_pairs.csv"]["rows"]
    a, b = pair["S0"], pair["S4"]
    if len(measured) != 1 or a["input_hash"] != b["input_hash"] or measured[0]["ramp_ok"] != "True":
        raise TeamError("常规日原始依据无法配对")
    delta = []
    for key in ("curtailment_mwh", "emissions_t"):
        value = float(b[key]) - float(a[key])
        if not math.isclose(value, float(measured[0][key]), abs_tol=1e-6):
            raise TeamError(f"配对表与原值不符。{key}")
        delta.append(f"{value:.2f}")
    expected = {
        "experiment": [f"{float(r['curtailment_mwh']):.2f}" for r in (a, b)],
        "workload": [f"{float(r['batch_executed_mwh']):.4f}" for r in (a, b)],
        "grid_carbon": delta,
        "publication": delta,
        "verifier": delta,
    }
    for role, answer in {**reports, "verifier": feedback}.items():
        text = json.dumps(answer, ensure_ascii=False).replace("−", "-").replace("－", "-")
        numbers = re.findall(r"(?<![A-Za-z0-9.])[-+]?\d+(?:\.\d+)?", text)
        if not set(expected[role]).issubset(numbers):
            raise TeamError(f"{role} 返回的数值与常规日数据不一致")
        if role == "workload" and not all(
            float(r["p95_start_wait_h"]) in map(float, numbers) for r in (a, b)
        ):
            raise TeamError("算力专家未正确报告两组 P95 等待时间")


def main():
    p = argparse.ArgumentParser(description="六角色 GPT-6.3 Astra 研究团队")
    task = p.add_mutually_exclusive_group(required=True)
    task.add_argument("--task", help="本次任务")
    task.add_argument("--smoke", action="store_true", help="对常规日运行六角色只读验收")
    p.add_argument("--all-roles", action="store_true", help="要求统筹派齐所有专家")
    p.add_argument("--case", help="附上五站表格中指定组和算例的实际记录，如 main/regular")
    p.add_argument("--study", action="store_true", help="附上五站研究稿及核查、统计表")
    p.add_argument("--apply", action="store_true", help="允许专家串行修改工作区")
    p.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    p.add_argument("--timeout", type=int, default=600, help="每次模型调用的时限（秒）")
    args = p.parse_args()
    if (
        (args.smoke and (args.apply or args.case or args.study))
        or args.timeout <= 0
        or (args.task is not None and not args.task.strip())
    ):
        p.error("验收测试只读，任务不可为空，超时必须为正数")
    name = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    folder = ROOT / "results" / "research_team" / name
    try:
        case = "main/regular" if args.smoke else args.case
        sources = snapshot(case, study=args.study)
        team = Team(folder, workers=args.workers, timeout=args.timeout, apply=args.apply)
        print(folder, flush=True)
        task = SMOKE if args.smoke else args.task
        if sources and not args.smoke:
            task += "\n统筹仅负责分工。专家和验收人将收到调度器从源文件读取、校验过哈希的 source_records。请直接核对其中的原始材料，无需再次读取相同文件。"

        def final_check(reports, feedback):
            if sources and not args.apply and sources != snapshot(case, study=args.study):
                raise TeamError("任务运行期间论文输入已变动，请按新数据复核")
            if args.smoke:
                smoke_check(reports, feedback, sources)

        print(
            team.run(task, sources=sources, all_roles=args.smoke or args.all_roles, check=final_check)
        )
        return 0
    except (TeamError, OSError, KeyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
