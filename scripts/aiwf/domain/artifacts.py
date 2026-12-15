# -*- coding: utf-8 -*-
# [自研工具] artifacts.py
# 名称：aiwf.domain.artifacts —— 交付物字段统一解析与 aiwf-artifacts/1 版本化清单（v5.0.0 自 scripts/artifacts.py 下沉）
# 用途：把 plan.yaml 步骤「交付物」解析成唯一结构化清单（原文/规范化文件/缺失/非文件说明/诊断与阻断），
#       供 checks.py plan 交付物对账、plan --json artifacts 清单、cleanup_task 保护清单共同消费。
# 适用场景：改动交付物解析口径、清理保护清单或 aiwf-artifacts/1 协议时回归；scripts/artifacts.py 薄壳 CLI 依赖本模块。
# 作者：ai-workflow 自研（架构评估 P0-1/P0-2，v4.51.4；2026-12-15 下沉 aiwf.domain）
# 仓库：https://github.com/Garvin666/ai-workflow-tools/blob/main/scripts/aiwf/domain/artifacts.py
"""[自研工具] aiwf.domain.artifacts —— 交付物字段的统一解析与版本化清单（v5.0.0 / 架构评估 P0-1、P0-2 下沉）。

实现自 `scripts/artifacts.py` 迁入 `aiwf.domain`（纯标准库，不依赖任何 checks_* 模块）；
`scripts/artifacts.py` 保留为薄壳（自研标注头 + CLI argparse + `_selftest` 夹具），
`checks_core` / `cleanup_task` 的既有名字与消费协议（`aiwf-artifacts/1`）不变。

仓库：技能仓 `scripts/aiwf/domain/artifacts.py`；工具仓同路径随发（`scripts/artifacts.py` 薄壳独立运行所需）。
"""
from __future__ import annotations

import re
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
