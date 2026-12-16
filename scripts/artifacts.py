# -*- coding: utf-8 -*-
# [自研工具] artifacts.py
# 名称：artifacts.py —— 交付物字段的统一解析与版本化清单（v4.51.4 / 架构评估 P0-1、P0-2）
# 用途：把 `plan.yaml` 的步骤 `交付物` 字段解析成**唯一一份**结构化清单（原文、规范化文件、
#       缺失、非文件说明、诊断与阻断项），供交付对账、检查点/取词与清理保护共同消费。
#       此前同一字段在 `checks_core.audit_step`、`checks_core._step_tokens`、
#       `cleanup_task.deliverable_paths` 三处各写一套规则：中文分号 `；`、带空格的 ` ／ `、
#       花括号 `{a,b}` 在对账端能拆出 2 个文件，在清理端只保护 0~1 个 ⇒ 已登记交付物进入
#       待清理清单（架构评估 2026-12-15 隔离复现）。本模块是唯一解析事实源。
# 适用场景：`checks.py plan` 的交付物对账、`checks.py plan --json` 的 artifacts 清单、
#           `cleanup_task.py` 的保护清单。**不适用**：从文本猜交付物（语义归模型/人）。
# 仓库：https://github.com/Garvin666/ai-workflow-skill
"""交付物字段统一解析。

设计口径（与既有 checks 风格一致）：
  · 切分：**先展开 `{a,b}` 花括号，再按 `[、,;；]` 与 `\\s／\\s` 切分**，每段剥掉**结尾**的
    括号注释（`路径（说明）`）与包裹引号/反引号。与旧 `checks_core.audit_step` 完全同口径
    ⇒ 109 份存量计划的对账结果不变（实测 0 差异）。
  · 换行 `\\n` **不是**已声明的分隔符：旧对账把它当作单个 token（通常判缺失），旧清理器
    却按行拆开（保护到 2 个）。本模块保留对账口径**不拆**，并把该形态登记为阻断诊断
    （`ambiguous_newline`）——清理前校验会因此 FAIL，清理器保持拒绝，不静默改行为。
  · `legacy_deliverable_paths()` 保留旧清理器的切分口径，**只用于保护并集与迁移对照**，
    不参与对账；并集保护只会多留文件（可重来），不会少保护。
  · 协议：`build_manifest()` 产出 `aiwf-artifacts/1`（版本 1），随 `checks.py plan --json`
    输出；清理器通过该结构化清单读取受保护文件（跨仓无需 import 本模块即可消费）。

用法：
    python scripts/artifacts.py --selftest     # 纯标准库，临时目录夹具，无副作用

退出码：0 = 自检全部通过；1 = 有用例不符。
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

from aiwf.domain.artifacts import (  # noqa: F401 —— 实现已下沉 aiwf.domain（v5.0.0）
    ARTIFACT_PROTOCOL,
    ARTIFACT_VERSION,
    FILE_EXT_RE,
    LEGACY_BRACKET_RE,
    LEGACY_EXT_RE,
    LEGACY_SPLIT_RE,
    SPLIT_RE,
    TRAILING_NOTE_RE,
    _WRAP,
    _exists,
    _expand_braces,
    _norm,
    _step_record,
    audit_step,
    build_manifest,
    candidate_paths,
    clean_token,
    deliverable_paths,
    expand_braces,
    is_file_like,
    legacy_deliverable_paths,
    protected_paths,
    split_tokens,
    step_tokens,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ── selftest ────────────────────────────────────────────────────────────────
def _selftest() -> int:
    total = bad = 0

    def case(name: str, cond: bool, extra: str = "") -> None:
        nonlocal total, bad
        total += 1
        if cond:
            print(f"  [ OK ] {name}" + (f" —— {extra}" if extra else ""))
        else:
            bad += 1
            print(f"  [FAIL] {name}" + (f" —— {extra}" if extra else ""))

    # A. 切分口径：三组分隔符与花括号必须与旧对账一致；换行保持不拆
    for raw in (
        "tasks/sample/tmp/a.txt;tasks/sample/tmp/b.txt",
        "tasks/sample/tmp/a.txt,tasks/sample/tmp/b.txt",
        "tasks/sample/tmp/a.txt、tasks/sample/tmp/b.txt",
        "tasks/sample/tmp/a.txt；tasks/sample/tmp/b.txt",
        "tasks/sample/tmp/a.txt ／ tasks/sample/tmp/b.txt",
        "tasks/sample/tmp/{a,b}.txt",
    ):
        toks = split_tokens(raw)
        case(f"切分为 2 token：{raw[:36]}…", toks == ["tasks/sample/tmp/a.txt", "tasks/sample/tmp/b.txt"],
             repr(toks))
    nl_toks = split_tokens("tasks/sample/tmp/a.txt\ntasks/sample/tmp/b.txt")
    case("换行不拆分（保持对账旧口径）", len(nl_toks) == 1 and "\n" in nl_toks[0], repr(nl_toks))

    # B. 清洗：括号注释/引号/反引号
    case("结尾括号注释剥离", clean_token("tasks/x/out/a.md（终稿）") == "tasks/x/out/a.md")
    case("文件名中间括号保留", clean_token("tasks/x/out/a(1).txt") == "tasks/x/out/a(1).txt")
    case("包裹引号/反引号剥离", clean_token("`tasks/x/out/a.md`") == "tasks/x/out/a.md")
    case("非文件型识别", not is_file_like("见说明") and is_file_like("tasks/x/out/a.txt"))

    # C. 对账与保护：7 组输入 + 缺失/非文件/真实存在
    with tempfile.TemporaryDirectory(prefix="aiwf_art_") as td:
        base = Path(td)
        task = base / "tasks" / "sample"
        tmp = task / "tmp"
        tmp.mkdir(parents=True)
        for name in ("a.txt", "b.txt", "scratch.txt"):
            (tmp / name).write_text("fixture", encoding="utf-8")
        variants = {
            ";": "tasks/sample/tmp/a.txt;tasks/sample/tmp/b.txt",
            ",": "tasks/sample/tmp/a.txt,tasks/sample/tmp/b.txt",
            "、": "tasks/sample/tmp/a.txt、tasks/sample/tmp/b.txt",
            "；": "tasks/sample/tmp/a.txt；tasks/sample/tmp/b.txt",
            " ／ ": "tasks/sample/tmp/a.txt ／ tasks/sample/tmp/b.txt",
            "braces": "tasks/sample/tmp/{a,b}.txt",
        }
        for key, raw in variants.items():
            step = {"id": 1, "状态": "完成", "交付物": raw}
            a = audit_step(step, base)
            prot = protected_paths({"steps": [step]}, base)
            want = {(tmp / "a.txt").resolve(), (tmp / "b.txt").resolve()}
            case(f"{key} 对账找到 2 个真实文件", a["交付物总数"] == 2 and a["存在数"] == 2, str(a))
            case(f"{key} 保护集含 a/b 两个文件（允许并集多保护）", want <= prot,
                 str(sorted(map(str, prot))))
            case(f"{key} 保护集不含普通中间文件", (tmp / "scratch.txt").resolve() not in prot)

        # 旧口径差异必须真实存在（证明并集保护不是空转）
        step_semi = {"id": 1, "状态": "完成", "交付物": "tasks/sample/tmp/a.txt；tasks/sample/tmp/b.txt"}
        legacy = legacy_deliverable_paths({"steps": [step_semi]}, base)
        canon = deliverable_paths({"steps": [step_semi]}, base)
        case("旧口径对 `；` 确实少保护（差异非空）",
             len(legacy) != 2 and len(canon) == 2, f"legacy={len(legacy)} canon={len(canon)}")

        # manifest 协议与阻断
        man = build_manifest({"steps": [{"id": 1, "状态": "完成",
                                         "交付物": variants["；"]}]}, base)
        case("manifest 协议/版本", man["protocol"] == ARTIFACT_PROTOCOL and man["version"] == ARTIFACT_VERSION)
        case("`；` 清单含 2 文件且无阻断",
             len(man["files"]) == 2 and not man["blocking"] and not man["diagnostics"])
        man_nl = build_manifest({"steps": [{"id": 1, "状态": "完成",
                                            "交付物": "tasks/sample/tmp/a.txt\ntasks/sample/tmp/b.txt"}]}, base)
        case("换行 → 阻断诊断 + 缺失登记（非静默）",
             bool(man_nl["blocking"]) and bool(man_nl["steps"][0]["缺失"])
             and any(d["类别"] == "ambiguous_newline" for d in man_nl["diagnostics"]))
        step_mix = {"id": 2, "状态": "完成",
                    "交付物": "tasks/sample/tmp/a.txt；tasks/sample/tmp/不存在.txt；见说明（人工确认）"}
        a2 = audit_step(step_mix, base)
        case("缺失与非文件分开报", a2["缺失"] == ["tasks/sample/tmp/不存在.txt"]
             and a2["非文件型"] == ["见说明"], str(a2))
        man2 = build_manifest({"steps": [step_mix]}, base)
        case("清单保留缺失/非文件说明",
             man2["steps"][0]["缺失"] == ["tasks/sample/tmp/不存在.txt"]
             and man2["steps"][0]["非文件"] == ["见说明"])

    print(f"=== artifacts selftest：{total - bad}/{total} 通过，FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="交付物字段统一解析与版本化清单（v4.51.4）")
    ap.add_argument("--selftest", action="store_true", help="运行内置自检（临时目录夹具）")
    args = ap.parse_args()
    if args.selftest:
        return _selftest()
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
