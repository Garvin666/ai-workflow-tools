#!/usr/bin/env python
# -*- coding: utf-8 -*-
# [自研工具] discussion_guard.py —— 讨论模式写操作校验器
# 用途：在 ai-workflow「讨论模式」（references/discussion-mode.md，DM0–DM4）运行期间，
#       校验一次写入是否落在允许边界内 —— 只允许在任务目录内写文档类文件，
#       且不得更新已存在的非讨论类文件。判路径与形态，不判内容语义。
# 适用场景：讨论模式内每次写文件之前（强制）；也可供人工抽查一段变更是否越界。
# 仓库：https://github.com/Garvin666/ai-workflow-tools
"""[自研工具] discussion_guard.py —— 讨论模式写操作校验器

名称：discussion_guard.py
用途：在 ai-workflow「讨论模式」（references/discussion-mode.md，DM0–DM4）运行期间，
      校验一次写入是否落在允许边界内 —— 只允许在**任务目录**内写**文档类**文件，
      且**不得更新已存在的非讨论类文件**。
适用场景：讨论模式内每次写文件之前（强制）；也可供人工抽查一段变更是否越界。
仓库：https://github.com/Garvin666/ai-workflow-tools

⭐ 它判的是**路径与形态**，不判内容语义（把实现写进 .md 拦不住，见契约 §7 第 2 条）。
⭐ 退出码四码语义（references/interface-contract.md）：
      0 全部放行 / 1 存在拒绝项 / 2 用法或前置条件错误 / 3 无法判定
⭐ 为什么 `0` 不能读成"讨论合规"：它只说明"写的位置对"。
"""

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VERSION = "1.0.0"

# 讨论类文件名（后缀另判）：命中即视为"讨论类文档"，允许**更新已存在的**同名文件
DISCUSSION_NAME_RE = re.compile(r"(讨论|方案说明|决策)")
DOC_SUFFIX = ".md"

EXIT_OK = 0
EXIT_REJECT = 1
EXIT_USAGE = 2
EXIT_UNKNOWN = 3


def _norm(p: Path) -> str:
    """Windows 大小写不敏感 + 相对段消除；跨平台统一用 normcase。"""
    return os.path.normcase(str(Path(p).resolve()))


def _inside(child: Path, parent: Path) -> bool:
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p + os.sep)


def judge_one(raw_path, task_dir: Path):
    """返回 (verdict, reason)。verdict ∈ {allow, reject, unknown}。"""
    if not raw_path or not str(raw_path).strip():
        return "unknown", "空路径"
    p = Path(raw_path)
    # 相对路径以 CWD 解析（调用方应尽量给绝对路径，避免歧义）
    ap = p if p.is_absolute() else (Path.cwd() / p)

    if not _inside(ap, task_dir):
        return "reject", "越出任务目录（讨论模式的写范围仅限 tasks/<任务>/）"

    if ap.suffix.lower() != DOC_SUFFIX:
        return "reject", "非文档类（后缀 %s；DM-N1 只允许 .md）" % (ap.suffix or "<无>")

    parent = ap.parent
    if not parent.exists():
        return "unknown", "父目录不存在：%s（不替使用者创建目录）" % parent

    if ap.exists():
        if ap.is_dir():
            return "reject", "目标是目录，不是文档"
        name = ap.name
        if not DISCUSSION_NAME_RE.search(Path(name).stem):
            return "reject", ("更新已存在的非讨论类文档（DM-N1）：%s —— "
                              "文件名须含「讨论 / 方案说明 / 决策」" % name)
        return "allow", "更新讨论类文档"
    return "allow", "新建文档（任务目录内）"


def run_check(paths, task_dir: Path, base=None, as_json=False):
    task_dir = Path(task_dir)
    if not task_dir.exists() or not task_dir.is_dir():
        print("[前置错误] 任务目录不存在或不是目录：%s" % task_dir, file=sys.stderr)
        return EXIT_USAGE
    base_p = Path(base) if base else None
    if base_p is not None and not base_p.exists():
        print("[前置错误] --base 不存在：%s" % base_p, file=sys.stderr)
        return EXIT_USAGE

    rows = []
    for raw in paths:
        verdict, reason = judge_one(raw, task_dir)
        rows.append({"path": str(raw), "verdict": verdict, "reason": reason})

    n_allow = sum(1 for r in rows if r["verdict"] == "allow")
    n_reject = sum(1 for r in rows if r["verdict"] == "reject")
    n_unknown = sum(1 for r in rows if r["verdict"] == "unknown")

    if as_json:
        print(json.dumps({"task": str(task_dir), "items": rows,
                          "summary": {"allow": n_allow, "reject": n_reject,
                                      "unknown": n_unknown}}, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            mark = {"allow": "允许", "reject": "拒绝", "unknown": "无法判定"}[r["verdict"]]
            print("[%s] %s —— %s" % (mark, r["path"], r["reason"]))
        print("结果：允许 %d / 拒绝 %d / 无法判定 %d" % (n_allow, n_reject, n_unknown))

    if n_reject:
        return EXIT_REJECT
    if n_unknown:
        return EXIT_UNKNOWN
    return EXIT_OK


# ---------------------------------------------------------------------------
# 自测：**第一条必须是「期望它红」**，否则测不出判据有没有接上
# ---------------------------------------------------------------------------

def _mk(root: Path, rel: str, text: str = "x") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def selftest() -> int:
    fails = []
    cases = []

    def case(name, expect_verdict, expect_reason_kw, path, task_dir):
        verdict, reason = judge_one(str(path), task_dir)
        ok = verdict == expect_verdict and expect_reason_kw in reason
        cases.append((name, expect_verdict, verdict, reason, ok))
        if not ok:
            fails.append("%s：期望 %s 实际 %s（%s）" % (name, expect_verdict, verdict, reason))

    tmp = Path(tempfile.mkdtemp(prefix="disc-guard-"))
    task = tmp / "tasks" / "任务A"
    task.mkdir(parents=True, exist_ok=True)
    outside = tmp / "tasks" / "任务Z"
    outside.mkdir(parents=True, exist_ok=True)

    # ---- 期望它红：三条（判据若不生效，这三条会变绿，自测即失败）----
    existing_report = _mk(task, "既有报告.md", "旧内容")
    case("R1 更新既有非讨论类 .md", "reject", "DM-N1", existing_report, task)

    code_file = _mk(task, "demo.py", "print(1)")
    case("R2 写非文档类 .py", "reject", "非文档类", code_file, task)

    outside_md = outside / "讨论纪要.md"
    case("R3 写到任务目录外", "reject", "越出任务目录", outside_md, task)

    # ---- 阴性对照：应当放行（证明不是"一律拒绝"的空转）----
    new_minutes = task / "讨论纪要.md"
    case("P1 新建讨论纪要.md", "allow", "新建文档", new_minutes, task)

    _mk(task, "决策-方案A.md", "旧")
    case("P2 更新讨论类文档（决策）", "allow", "更新讨论类文档", task / "决策-方案A.md", task)

    _mk(task, "方案说明-缓存.md", "旧")
    case("P3 更新讨论类文档（方案说明）", "allow", "更新讨论类文档", task / "方案说明-缓存.md", task)

    case("P4 新建任意名 .md（不覆盖任何东西）", "allow", "新建文档", task / "随手笔记.md", task)

    # ---- 无法判定 ----
    case("U1 父目录不存在", "unknown", "父目录不存在", task / "不存在子目录" / "讨论纪要.md", task)

    # ---- 空集/边界：空路径不得被当成"放行" ----
    case("U2 空路径", "unknown", "空路径", "", task)

    # 自证非空转：行数≠0、且三类判定都出现过
    verdicts = {c[2] for c in cases}
    if len(cases) < 9:
        fails.append("用例数 %d < 9，自测覆盖面不足" % len(cases))
    if len(verdicts) < 3:
        fails.append("仅出现 %d 类判定（%s），未覆盖 allow/reject/unknown 三类"
                     % (len(verdicts), ",".join(sorted(verdicts))))
    n_red = sum(1 for c in cases if c[1] == "reject")
    if n_red < 3:
        fails.append("「期望它红」用例仅 %d 条 < 3" % n_red)

    print("== discussion_guard.py --selftest ==")
    for name, exp, got, reason, ok in cases:
        print("[%s] %-28s 期望=%-7s 实际=%-7s %s"
              % ("PASS" if ok else "FAIL", name, exp, got, reason))
    print("用例 %d 条（期望红 %d 条，判定类型 %d 类）"
          % (len(cases), n_red, len(verdicts)))

    # 退出码语义自证：跑一次真实 run_check，红用例必须给出 1
    rc = run_check([str(code_file)], task)
    print("退出码自证：写 .py → rc=%d（期望 %d）" % (rc, EXIT_REJECT))
    if rc != EXIT_REJECT:
        fails.append("退出码自证失败：rc=%d" % rc)

    rc_ok = run_check([str(new_minutes)], task)
    print("退出码自证：新建讨论纪要 → rc=%d（期望 %d）" % (rc_ok, EXIT_OK))
    if rc_ok != EXIT_OK:
        fails.append("退出码自证失败（放行分支）：rc=%d" % rc_ok)

    if fails:
        print("\n自测未通过（%d 项）：" % len(fails))
        for f in fails:
            print(" - " + f)
        return EXIT_REJECT
    print("\n自测通过：%d/%d 全绿" % (len(cases), len(cases)))
    return EXIT_OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="discussion_guard.py",
        description="讨论模式写操作校验器（只判路径与形态，不判内容语义）")
    ap.add_argument("--version", action="version", version=VERSION, help="显示讨论模式检查器版本并退出")
    ap.add_argument("--selftest", action="store_true", help="跑自测（含「期望它红」用例）")
    sub = ap.add_subparsers(dest="cmd")

    c = sub.add_parser("check", help="校验一批写入路径")
    c.add_argument("--task", required=True, help="任务目录（tasks/<任务>），写入范围基准")
    c.add_argument("--base", default=None, help="工作区根（可选，仅前置存在性校验）")
    c.add_argument("--json", action="store_true", help="机器可读输出")
    c.add_argument("paths", nargs="+", help="待校验的路径")

    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.cmd == "check":
        return run_check(args.paths, Path(args.task), args.base, args.json)

    ap.print_help()
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
