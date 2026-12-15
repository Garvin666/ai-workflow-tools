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

ARTIFACT_PROTOCOL = "aiwf-artifacts/1"
ARTIFACT_VERSION = 1

#: 已声明的交付物分隔符（与旧 checks_core.audit_step 的 `[、,;；]|\s／\s` 完全一致）。
SPLIT_RE = re.compile(r"[、,;；]|\s／\s")
#: 旧 cleanup_task 的切分口径（仅并集保护/迁移对照用，不用于对账）。
LEGACY_SPLIT_RE = re.compile(r"[,;、\n]+")
#: 结尾括号注释（全角/半角），如 `path/文件.md（说明）`。
TRAILING_NOTE_RE = re.compile(r"[（(][^）)]*[）)]\s*$")
#: 旧清理器剥括号口径：去掉任意位置的括号组（用于复现旧结果，不用于新解析）。
LEGACY_BRACKET_RE = re.compile(r"[（(].*?[）)]")
FILE_EXT_RE = re.compile(r"\.[A-Za-z0-9]{1,5}$")
LEGACY_EXT_RE = re.compile(r"\.[A-Za-z0-9]{1,6}$")
_WRAP = "`\"'"


def _expand_braces(token: str) -> list[str]:
    """展开 `{a,b}` 花括号组合（plan 中常见的批量路径写法）。"""
    m = re.search(r"\{([^{}]*)\}", token)
    if not m:
        return [token]
    out = []
    for part in m.group(1).split(","):
        out.extend(_expand_braces(token[: m.start()] + part.strip() + token[m.end():]))
    return out


expand_braces = _expand_braces


def clean_token(token: str) -> str:
    """剥掉结尾括号注释与包裹的引号/反引号，去首尾空白。"""
    token = TRAILING_NOTE_RE.sub("", str(token)).strip()
    return token.strip(_WRAP).strip()


def is_file_like(token: str) -> bool:
    """是否按文件路径处理：带 `/` 或 `\\`，或以 1–5 位字母数字后缀结尾。"""
    tok = clean_token(token)
    if not tok:
        return False
    return bool(FILE_EXT_RE.search(tok)) or "/" in tok or "\\" in tok


def split_tokens(raw: str) -> list[str]:
    """把 `交付物` 原文切成 token 列表（花括号展开 → 分隔符切分 → 清洗）。"""
    out: list[str] = []
    for variant in _expand_braces(str(raw or "").strip()):
        out.extend(clean_token(t) for t in SPLIT_RE.split(variant) if t.strip())
    return out


def step_tokens(step: dict) -> list[str]:
    """步骤 `交付物` 字段的 token 列表（与 `audit_step` 同一口径）。"""
    return split_tokens(str(step.get("交付物", "") or "").strip())


def candidate_paths(token: str, base: Path) -> list[Path]:
    """相对路径只以 `base` 为基准；工作区根之外的文件必须写绝对路径。

    ⚠️ 刻意**只保留唯一候选** `base/<p>`（沿用 v2.5.2 收窄口径）：旧的
    `~/.workbuddy/<p>` 与 `base.parent/<p>` 两条兜底通道会让不存在的交付物被同名文件
    「救活」（假 PASS）或越过工作区根（撞红线③）。
    """
    raw = clean_token(token)
    if not raw:
        return []
    p = Path(raw)
    if p.is_absolute():
        return [p]
    return [base / p]


def _exists(token: str, base: Path) -> bool:
    try:
        return any(c.exists() for c in candidate_paths(token, base))
    except OSError:
        return False


def _norm(p: Path) -> str:
    try:
        return p.resolve().as_posix()
    except OSError:
        return p.as_posix()


def audit_step(step: dict, base: Path) -> dict:
    """单步对账结果：{id, 状态, 交付物总数, 存在数, 缺失, 非文件型}（旧返回结构不变）。"""
    raw = str(step.get("交付物", "") or "").strip()
    tokens = split_tokens(raw)
    missing, nonfile = [], []
    total = 0
    for token in tokens:
        if not is_file_like(token):
            nonfile.append(token)
            continue
        total += 1
        if not _exists(token, base):
            missing.append(token)
    return {
        "id": step.get("id", "?"),
        "状态": str(step.get("状态", "") or "").strip(),
        "交付物总数": total,
        "存在数": total - len(missing),
        "缺失": missing,
        "非文件型": nonfile,
    }


def deliverable_paths(data: dict, base: Path) -> set:
    """统一解析：plan 所有步骤里文件型交付物的绝对路径集合（`resolve()` 后）。"""
    out: set = set()
    for s in data.get("steps") or []:
        if not isinstance(s, dict):
            continue
        for token in split_tokens(str(s.get("交付物", "") or "")):
            if not is_file_like(token):
                continue
            for cand in candidate_paths(token, base):
                try:
                    out.add(cand.resolve())
                except OSError:
                    continue
    return out


def legacy_deliverable_paths(data: dict, base: Path) -> set:
    """旧 `cleanup_task.deliverable_paths` 口径（保留用于保护并集与迁移对照）。

    ⚠️ 旧口径不认 `；`、` ／ `、花括号，且按 `\n` 切分 —— 对账端与清理端的差异正来自这里。
    新代码只用它做**并集保护**（多保护无害）与清单里的对照信息，不得再用它对账。
    """
    out: set = set()
    for s in data.get("steps") or []:
        if not isinstance(s, dict):
            continue
        raw = str(s.get("交付物", "") or "")
        for part in LEGACY_SPLIT_RE.split(raw):
            part = LEGACY_BRACKET_RE.sub("", part).strip().strip(_WRAP)
            if not part or len(part) > 260:
                continue
            if not (("/" in part or "\\" in part) or LEGACY_EXT_RE.search(part)):
                continue
            cand = Path(part)
            if not cand.is_absolute():
                cand = base / part
            try:
                out.add(cand.resolve())
            except OSError:
                continue
    return out


def protected_paths(data: dict, base: Path) -> set:
    """清理保护用的并集：统一解析 ∪ 旧口径（只多保护，不会少保护）。"""
    return deliverable_paths(data, base) | legacy_deliverable_paths(data, base)


def _step_record(step: dict, base: Path) -> dict:
    sid = str(step.get("id", "?"))
    raw = str(step.get("交付物", "") or "").strip()
    tokens = split_tokens(raw)
    files: list[str] = []
    missing: list[str] = []
    nonfile: list[str] = []
    items: list[dict] = []
    ambiguous: list[str] = []
    for token in tokens:
        fl = is_file_like(token)
        entry: dict = {"原文": token, "文件型": fl}
        if fl:
            cands = candidate_paths(token, base)
            paths = [_norm(c) for c in cands]
            exists = _exists(token, base)
            entry["路径"] = paths[0] if len(paths) == 1 else paths
            entry["存在"] = exists
            if "\n" in token or "\r" in token:
                ambiguous.append(token)
            if exists:
                files.append(paths[0])
            else:
                missing.append(token)
        else:
            nonfile.append(token)
        items.append(entry)
    rec: dict = {
        "step_id": sid,
        "状态": str(step.get("状态", "") or "").strip(),
        "交付物原文": raw,
        "文件": files,
        "缺失": missing,
        "非文件": nonfile,
        "tokens": items,
    }
    # 迁移对照（仅登记，不阻断）：旧清理口径与新清单不同的文件集合。
    legacy: set[str] = set()
    for part in LEGACY_SPLIT_RE.split(raw):
        part = LEGACY_BRACKET_RE.sub("", part).strip().strip(_WRAP)
        if not part or len(part) > 260:
            continue
        if not (("/" in part or "\\" in part) or LEGACY_EXT_RE.search(part)):
            continue
        cand = Path(part)
        if not cand.is_absolute():
            cand = base / part
        try:
            legacy.add(_norm(cand))
        except OSError:
            continue
    cur = set(files)
    if legacy != cur:
        rec["对照差异"] = {
            "旧口径文件": sorted(legacy - cur),
            "仅新口径": sorted(cur - legacy),
        }
    if ambiguous:
        rec["歧义"] = [t[:120] for t in ambiguous]
    return rec


def build_manifest(data: dict, base: Path) -> dict:
    """构建 `aiwf-artifacts/1` 版本化清单（交付物解析的唯一结构化出口）。

    返回键：protocol / version / base / steps / files / diagnostics / blocking。
    `blocking` 只收**解析层无法判定**的项（如换行歧义）；交付物缺失由对账 FAIL 负责，
    不在本层重复阻断。`diagnostics` 记录阻断项，供 JSON 消费者直接展示。
    """
    base_p = Path(base)
    steps_out: list[dict] = []
    all_files: list[str] = []
    diagnostics: list[dict] = []
    blocking: list[dict] = []
    for s in data.get("steps") or []:
        if not isinstance(s, dict):
            continue
        rec = _step_record(s, base_p)
        steps_out.append(rec)
        all_files.extend(rec["文件"])
        if rec.get("歧义"):
            sid = rec["step_id"]
            for tok in rec["歧义"]:
                diagnostics.append({
                    "级别": "阻断",
                    "类别": "ambiguous_newline",
                    "步骤": sid,
                    "说明": "交付物 token 含换行：对账口径不拆（判缺失）、旧清理按行拆；"
                            "分隔符未声明，禁止据此执行清理",
                    "原文": tok,
                })
            blocking.append({
                "item": f"步骤 {sid} 交付物可判定",
                "note": "含换行分隔的交付物（路径歧义，禁止清理）",
            })
    # 去重保持排序稳定
    files = sorted(dict.fromkeys(all_files))
    return {
        "protocol": ARTIFACT_PROTOCOL,
        "version": ARTIFACT_VERSION,
        "base": _norm(base_p),
        "steps": steps_out,
        "files": files,
        "diagnostics": diagnostics,
        "blocking": blocking,
    }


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
