# -*- coding: utf-8 -*-
"""Export the rewritten case-study section as a stand-alone review draft."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "paper" / "manuscript_zh.md"
OUT = ROOT / "paper" / "实例研究_改写稿.md"

s = MD.read_text(encoding="utf-8")
a = s.index("## 3 算例设置与对比方案")
b = s.index("## 5 讨论")
body = s[a:b].rstrip()
if body.endswith("---"):
    body = body[:-3].rstrip()

head = """# 第 3–4 节改写稿：算例设置与算例分析

> 本稿按工作区参考论文的案例研究叙述格式重写：以 Liu 等（*Renewable Energy* 256 (2026) 124626）§4“案例研究”的“测试系统与参数 → 案例矩阵 → 结果表 → 机制分析 → 敏感性”为主线，兼采 Song 等（*Renewable Energy*）§7“算例分析”的“测试系统与对比案例设计 → 系统层面结果 → 机制分节”结构，以及 Ye 等（*Applied Energy* 402 (2026) 126971）§5“案例研究”的“实验设置 → 结果分析 → 机制 → 敏感性”收尾方式。
>
> 表号、图号与 `paper/manuscript_zh.md` 正式稿一致；本文件只是便于审阅的抽出稿，不单独维护数值。

---

"""

OUT.write_text(head + body + "\n", encoding="utf-8")
print("wrote", OUT, "chars", len(head + body))
