# -*- coding: utf-8 -*-
# [自研工具] memory_handoff.py
# 用途：ai-workflow 记忆写入、交接与共享导出引擎 —— 把任务收尾整理出的交接文档 / 会话记忆落位到知识库
#       40-记忆（记忆库）区（含结构校验、幂等备份），重建记忆索引、输出自升级统计，并把该区只读导出为
#       宿主可加载的共享快照（pull）。2026-10-19 起按「记忆库」两库结构落位：
#       会话记忆 → 用户记忆库\会话记忆\，交接 → 工作记忆库\交接\，画像 → 用户记忆库\画像\。
#       2026-10-19 起落位**自带条目契约 frontmatter**（id/kind/layer/scope/status/confidence/
#       provenance/review，契约见知识库《记忆库第二大脑架构设计》§3.3）；--no-fm 可关。
# 适用场景：ai-workflow L1／L2 任务阶段 6 收尾，及各宿主开工时刷新共享记忆（见 references/memory-handoff.md）。
# 作者：ai-workflow 自研（机制-记忆管理与交接自升级-2026-10-16，2026-10-16；pull 导出于 2026-10-16）
# 仓库：https://github.com/Garvin666/ai-workflow-tools/blob/main/scripts/memory_handoff.py
# ⚠️ 标注头**写两处**是刻意的，不是冗余：顶上这组 `#` 注释行才是**机器判据**
#    （`scripts/push_router.py::scan_selftool_header` 只认前 40 行内的注释行），
#    下面 docstring 里的同名块是给人读的复述。**改一处必须同步另一处**，否则分流会被判「无标注头」。
"""[自研工具] memory_handoff —— ai-workflow 记忆写入、交接与共享导出引擎
用途：把任务收尾整理出的交接文档 / 会话记忆落位到知识库 40-记忆 区（含结构校验、幂等备份），
     重建记忆索引、输出自升级统计，并把该区只读导出成宿主可加载的共享快照。语义（内容撰写）归模型，
     算术与判据（路径/校验/备份/计数/指纹）归本脚本。落位时自动写条目契约 frontmatter（--no-fm 可关）。
适用场景：ai-workflow L1／L2 任务阶段 6 收尾（手动触发，见 references/memory-handoff.md）
仓库：https://github.com/Garvin666/ai-workflow-tools

子命令：
  place   落位一篇交接/会话记忆（结构校验 → 备份 → 写契约块 → 写入）
  index   重建 40-记忆/00-记忆索引.md（按项目分组，幂等）
  pull    只读导出共享快照（内容指纹幂等；写面不碰 40-记忆）
  stats   输出统计 JSON（供自升级决策）
  backup  备份指定文件（.bak-<ts>）
  selftest  自测（含阴性对照）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_ROOT = Path(r"E:\ChatGPT\知识库\40-记忆")

# ---- 记忆库两库结构（2026-10-19 起；口径见知识库 40-记忆\README.md）----
# 用户记忆库记「人」，工作记忆库记「活儿」；两棵子树互不写入。
USER_LIB = "用户记忆库"
WORK_LIB = "工作记忆库"
KIND_DIR = {"handoff": f"{WORK_LIB}/交接", "memory": f"{USER_LIB}/会话记忆"}
LAYER_DIR = {
    "交接": f"{WORK_LIB}/交接",
    "会话记忆": f"{USER_LIB}/会话记忆",
    "画像": f"{USER_LIB}/画像",
    # 2026-10-27 补：以下三层 README 已登记为在用/按需层，但此前未进 LAYER_DIR，
    # 导致 index 只扫「会话记忆／交接」⇒ 画像与经验沉淀静默不入索引。
    "问答记忆": f"{USER_LIB}/问答记忆",
    "经验沉淀": f"{WORK_LIB}/经验沉淀",
    "场景": f"{WORK_LIB}/场景",
}
#: 2026-10-16 前平铺的存量，拆分后绝对路径为 用户记忆库/会话记忆/*.md
LEGACY_DIR = f"{USER_LIB}/会话记忆"
CORRECTION_FILE = f"{WORK_LIB}/纠错账本.md"
INDEX_FILE = "00-记忆索引.md"


# pull 的分层取舍（口径同 references/memory-handoff.md §导出轨）：
# 画像与索引是「每次开工都该读」的稳定层，流水层按项目只取最近 N 篇。
PULL_DEFAULT_KINDS = ("画像", "索引", "交接")
PULL_KINDS = ("画像", "索引", "交接", "会话记忆")
PULL_RECENT_DEFAULT = 2
PULL_MAX_BYTES_DEFAULT = 200_000

# 结构判据：按顺序出现的关键节（正则，容忍「一、二、三」编号与变体措辞）
HANDOFF_SECTIONS = [r"^##\s+.*内容", r"^##\s+.*结果", r"^##\s+.*后续"]
MEMORY_SECTIONS = [
    r"^##\s+.*任务与结果",
    r"^##\s+.*关键决策",
    r"^##\s+.*偏好信号",
    r"^##\s+.*未决",
    r"^##\s+.*重要事实",
]
PLACEHOLDER_RE = re.compile(r"<[^<>\n]{1,20}>|TODO|TBD|xxx|XXX|待填")


def ts() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def read_exact(p: Path) -> str:
    """按字节保真读文本（newline="" 禁行尾转换）。3.12/3.13 双兼容。

    ⚠️ 用 open(...) 而非 Path.read_text(newline=...)：`newline` 参数是 **Python 3.13+ 独有**，
    在 3.12（本机 Anaconda 默认解释器）下抛 TypeError ⇒ `index` 路径整体崩栈
    （2026-10-16 实测：3.12 下 rc=1、3.13 venv 才通。属「环境依赖型崩栈」——本机默认解释器
    恰好是旧版，任何按默认解释器调用的会话都会撞上）。
    """
    with open(p, "r", encoding="utf-8", newline="") as f:
        return f.read()


def check_structure(text: str, kind: str) -> list[str]:
    """返回问题列表（空 = 通过）。判据：各关键节按顺序各出现 ≥1 次。"""
    pats = HANDOFF_SECTIONS if kind == "handoff" else MEMORY_SECTIONS
    problems: list[str] = []
    last = -1
    lines = text.splitlines()
    for pat in pats:
        rx = re.compile(pat)
        pos = next((i for i, ln in enumerate(lines) if rx.match(ln)), -1)
        if pos == -1:
            problems.append(f"缺节或有误：/{pat}/ 未按预期出现")
        elif pos <= last:
            problems.append(f"节序错误：/{pat}/ 出现位置不在前一节之后")
        else:
            last = pos
    if not text.strip():
        problems.append("内容为空")
    return problems


def check_placeholders(text: str) -> list[str]:
    hits = PLACEHOLDER_RE.findall(text)
    # 排除合法的 HTML/双链等：仅当命中片段像占位符时报警（保守：直接报但限长）
    return [h for h in hits if not h.startswith("[[")][:5]


#: 备份保留上限（2026-10-27 立）：同一原文件只留最近 BACKUP_KEEP 个备份。
#: 此前无上限 ⇒ `00-记忆索引.md` 一日能堆 20+ 个、半年累积 168 个（10-27 已归档一批）。
#: ⚠️ 只清理**本函数自己产出**的标准时间戳后缀 `.bak-\d{8}-\d{6}`；手工备份与
#: 其它后缀（如 `.bak-before-v4.38.0-20261016`、`.bak-20261019-1720-场景前`）
#: **一律不碰** —— 宁可留着堆，也不能删掉认不出的东西。
BACKUP_KEEP = 5
_BAK_TS_RE = re.compile(r"\.bak-\d{8}-\d{6}$")


def _prune_backups(p: Path, keep: int) -> list[Path]:
    """同一原文件只保留最近 `keep` 个标准 `.bak`，返回被删列表。`keep <= 0` 表示不清理。

    排序按**文件名**而非 mtime：`.bak-YYYYMMDD-HHMMSS` 字典序即时间序，且复制/移动
    不改文件名、会改 mtime ⇒ 按名字更可靠。
    """
    if keep <= 0:
        return []
    prefix = p.name + ".bak-"
    cands: list[tuple[str, Path]] = []
    for f in p.parent.iterdir():
        if not f.is_file() or not f.name.startswith(prefix):
            continue
        if _BAK_TS_RE.search(f.name):
            cands.append((f.name, f))
    cands.sort(key=lambda t: t[0])
    removed: list[Path] = []
    for _, f in cands[:max(0, len(cands) - keep)]:
        try:
            f.unlink()
            removed.append(f)
        except OSError:
            pass  # 删不掉（占用/只读）就留着，不阻断主流程
    return removed


def backup_file(p: Path, keep: int | None = None) -> Path | None:
    if not p.exists():
        return None
    b = p.with_name(f"{p.name}.bak-{ts()}")
    shutil.copy2(p, b)
    _prune_backups(p, BACKUP_KEEP if keep is None else keep)
    return b


# ---- 条目契约 frontmatter（2026-10-19 起；契约见知识库《记忆库第二大脑架构设计》§3.3）----
# 落位即自带契约块，不再依赖「收尾时记得手工跑一次 mem fm」。
# 本脚本**自实现**这段序列化、不 import 知识库里的 mem.py：技能要能在任何工作区独立运行。
# 代价是同一套格式有两处实现 ⇒ 用真实产物做互锁：mem.py 的自检会读取
# 30-产出/记忆库工具/fixtures/place-产物.md（本脚本 place 的**真实**输出）并跑契约校验，
# 格式一旦漂移，mem.py selftest 立刻变红。
FM_KIND = {"handoff": ("handoff", "M1"), "memory": ("record", "M1")}
FM_HALF_LIFE = {"handoff": 90, "record": 90}
#: 与 mem.py 的 _ID_BAD 保持同源：空白、路径分隔符，以及会破坏 YAML 纯量 /
#: flow map / wiki 链接的元字符。中文、希腊字母、全角括号一律放行。
FM_ID_BAD = set(" \t\r\n,{}[]#&*!|>'\"%@`/\\:?<>")
#: 关系枚举（契约 §3.3 五种）。place --link 只允许这五种，不让人手打自造关系。
FM_RELATIONS = ("supersedes", "refines", "contradicts", "derived_from", "applies_to")


def fm_split_block(text: str):
    """字节精确切出首块 frontmatter，返回 (block|None, rest)。未闭合按「没有块」处理。

    不用正则：回填/落位的不变量是「正文一个字节都不许变」，需要一个能原样还原文的切法。
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "".join(lines[:i + 1]), "".join(lines[i + 1:])
    return None, text


def fm_foreign_lines(block: str | None) -> list[str]:
    """外来 frontmatter 的内部原始行（逐字保留，不重排不重格式化）。"""
    if block is None:
        return []
    out = list(block.splitlines(keepends=True)[1:-1])
    if out and not out[-1].endswith("\n"):
        out[-1] += "\n"
    return out


def fm_build(*, kind: str, project: str, task: str, when: str, hhmm: str,
             src: str) -> str:
    """生成契约块。字段顺序与 mem.py 的 build_frontmatter 一致，保证 diff 稳定。"""
    ck, layer = FM_KIND[kind]
    eid = re.sub(r"\s+", "-", f"{when}-{hhmm}-{task}".strip())
    eid = "".join("-" if c in FM_ID_BAD else c for c in eid)
    hl = FM_HALF_LIFE[ck]
    try:
        nxt = (datetime.strptime(when, "%Y-%m-%d")
               + timedelta(days=hl)).strftime("%Y-%m-%d")
    except ValueError:
        nxt = ""
    ref = Path(src).as_posix()          # 用 / 而非 \：反斜杠在 YAML 里要转义
    at = f"{when}T{hhmm[:2]}:{hhmm[2:]}" if len(hhmm) == 4 else f"{when}T{hhmm}"
    out = ["---",
           f"id: mem-{ck}-{eid}",
           f"kind: {ck}",
           f"layer: {layer}",
           f"scope: project:{project}",
           "status: active",
           "confidence: 1",
           "provenance:",
           "  source: task",
           f"  ref: {ref}",
           f"  at: {at}",
           "review:",
           f"  half_life_d: {hl}",
           "  pinned: false"]
    if nxt:
        out.append(f"  next_check: {nxt}")
    out.append("---")
    return "\n".join(out) + "\n"


def fm_apply(text: str, *, kind: str, project: str, task: str, when: str,
             hhmm: str, src: str):
    """把契约块贴到正文前。返回 (新全文, 状态说明)。

    三条幂等语义（对应 selftest fixture 14–16）：
      · 草稿已带含 id 的契约块 → 原样沿用，不再叠一块（二次 place 不叠加）
      · 草稿带无 id 的外来块（tags/created 这类自用注释）→ 外来行逐字保留，契约段在前
      · 没有块 → 直接加
    """
    block, rest = fm_split_block(text)
    if block is not None:
        inner = block.splitlines()[1:-1]
        if any(re.match(r"^id\s*:", ln) for ln in inner):
            return text, "沿用草稿自带契约块"
        foreign = fm_foreign_lines(block)
        return (fm_build(kind=kind, project=project, task=task, when=when,
                         hhmm=hhmm, src=src)
                + "".join(foreign) + rest), "已加块并保留外来字段"
    return (fm_build(kind=kind, project=project, task=task, when=when,
                     hhmm=hhmm, src=src) + text), "已加块"


def fm_insert_links(text: str, links: list[tuple[str, str]]) -> str:
    """把 {rel, id} 追加进已有的契约块。同一条不重复写。

    为什么不是在 fm_build 里拼：place 有「草稿已带契约块就沿用」这条幂等语义
    （fixture 14），那时块不是我们生成的，只能在事后往里插 —— 两路都得覆盖。
    """
    block, rest = fm_split_block(text)
    if block is None:
        return text
    lines = block.splitlines(keepends=True)
    if len(lines) < 3:
        return text
    close = len(lines) - 1
    todo = []
    for rel, dst in links:
        want = f"{{rel: {rel}, id: {dst}}}"
        if any(l.strip().startswith("- {") and f"rel: {rel}" in l and f"id: {dst}" in l
               for l in lines[1:close]):
            continue
        todo.append(want)
    if not todo:
        return text
    for i in range(1, close):
        if lines[i].rstrip("\r\n") == "links:":
            last = i
            for j in range(i + 1, close):
                if lines[j][:1] in (" ", "\t"):
                    last = j
                elif lines[j].strip():
                    break
            if not lines[last].endswith("\n"):
                lines[last] += "\n"
            for k, want in enumerate(todo):
                lines.insert(last + 1 + k, f"  - {want}\n")
            return "".join(lines) + rest
    seg = ["links:\n"] + [f"  - {w}\n" for w in todo]
    for i in range(1, close):
        if lines[i].rstrip("\r\n") == "provenance:":      # 按契约字段序插在前面
            lines[i:i] = seg
            return "".join(lines) + rest
    lines[close:close] = seg
    return "".join(lines) + rest


def fm_parse_links(raw: list[str] | None) -> tuple[list[tuple[str, str]], list[str]]:
    """`rel:id` 列表 → [(rel, id)]，同时把不合法项挑出来（不静默丢）。"""
    good, bad = [], []
    for item in raw or []:
        if ":" not in item:
            bad.append(item)
            continue
        rel, dst = item.split(":", 1)
        rel, dst = rel.strip(), dst.strip()
        if rel not in FM_RELATIONS or not dst:
            bad.append(item)
            continue
        good.append((rel, dst))
    return good, bad


def cmd_place(args) -> int:
    root = Path(args.root)
    src = Path(args.src)
    if not src.is_file():
        print(f"[ERR] 源文件不存在：{src}")
        return 2
    if args.kind not in KIND_DIR:
        print(f"[ERR] --kind 只能是 {sorted(KIND_DIR)}")
        return 2
    with open(src, "r", encoding="utf-8", newline="") as f:
        text = f.read()  # ⚠️ newline="" 保真：Windows 默认会把 \n 转成 \r\n（2026-10-16 实测踩中）
    problems = check_structure(text, args.kind)
    if problems:
        print("[FAIL] 结构校验未过：")
        for p in problems:
            print(f"  - {p}")
        return 1
    ph = check_placeholders(text)
    if ph:
        print(f"[WARN] 疑似占位符 {ph} —— 请确认这是正文内容而非未填模板（不阻断）")
    when = args.date or datetime.now().strftime("%Y-%m-%d")
    hhmm = args.time or datetime.now().strftime("%H%M")
    dest_dir = root / KIND_DIR[args.kind] / args.project
    dest = dest_dir / f"{when}-{hhmm}-{args.task}.md"
    # 同日同任务、异时间 ⇒ 可能是「想更新却写成新增」：显式 WARN（不阻断）。同名同时间 = 更新（走 .bak）。
    if dest_dir.is_dir():
        siblings = [p.name for p in sorted(dest_dir.glob(f"{when}-*-{args.task}.md"))
                    if p.name != dest.name and ".bak" not in p.name]
        if siblings:
            print(f"[WARN] 当日同任务已有 {len(siblings)} 篇：{'、'.join(siblings)}"
                  f" ⇒ 若意图是**更新**既有篇目，请传 --date {when} --time <原HHmm>；"
                  f"否则本次将**新增一篇**（同主题多次归档的既定语义）")
    if args.dry_run:
        print(f"[DRY] 将写入：{dest}（校验已过；备份：{'有' if dest.exists() else '无'}）")
        return 0
    out_text = text
    fm_note = "关闭（--no-fm）"
    if not getattr(args, "no_fm", False):
        out_text, fm_note = fm_apply(text, kind=args.kind, project=args.project,
                                     task=args.task, when=when, hhmm=hhmm,
                                     src=args.src)
        links, bad_links = fm_parse_links(getattr(args, "link", None))
        if bad_links:
            print(f"[ERR] --link 不合法：{bad_links}（格式 rel:id，"
                  f"rel 须为 {'/'.join(FM_RELATIONS)}）—— 未写入")
            return 2
        if links:
            before = out_text
            out_text = fm_insert_links(out_text, links)
            added = sum(1 for l in out_text.splitlines() if l.strip().startswith("- {rel:")) \
                - sum(1 for l in before.splitlines() if l.strip().startswith("- {rel:"))
            fm_note += f"；links 新增 {added} 条"
    dest_dir.mkdir(parents=True, exist_ok=True)
    b = backup_file(dest)
    with open(dest, "w", encoding="utf-8", newline="") as f:
        f.write(out_text)  # ⚠️ newline=""：逐字节保真，禁行尾转换（同读侧，2026-10-16 修）
    line_count = len(out_text.splitlines())
    print(f"[OK] 已写入：{dest}")
    print(f"     行数 {line_count} ｜ 字节 {dest.stat().st_size}"
          + (f" ｜ 旧版备份：{b.name}" if b else " ｜ 无旧版"))
    print(f"     条目契约：{fm_note}")
    return 0


def scan(root: Path) -> dict:
    """扫描记忆库：两库分层新文件 ＋ 画像（平铺、无项目层）＋ 平铺存量。"""
    out: dict = {"交接": {}, "会话记忆": {}, "经验沉淀": {}, "画像": [], "存量平铺": []}
    for kind_dir in ("交接", "会话记忆", "经验沉淀"):
        d = root / LAYER_DIR[kind_dir]
        if not d.is_dir():
            continue
        for proj in sorted(p for p in d.iterdir() if p.is_dir()):
            files = sorted(f for f in proj.glob("*.md")
                           if ".bak" not in f.name)
            if files:
                out[kind_dir][proj.name] = [f.name for f in files]
    prof = root / LAYER_DIR["画像"]
    if prof.is_dir():
        # 画像没有项目子目录，直接平铺；README.md 不计入条目
        out["画像"] = sorted(f.name for f in prof.glob("*.md")
                             if ".bak" not in f.name and f.name != "README.md")
    legacy = root / LEGACY_DIR
    if legacy.is_dir():
        out["存量平铺"] = sorted(
            f.name for f in legacy.glob("*.md") if ".bak" not in f.name)
    return out


def legacy_residue(root: Path) -> list[str]:
    """旧路径残渣：两库化（2026-10-19）之后仍写在根级 `<层>/` 的 .md。

    多宿主各持一份引擎，旧副本按旧路径写入不会报错；而 index/stats 只扫两库
    ⇒ 残渣「静默不可见」。这里只报警、不搬动（搬动属结构性操作，须人工确认）。
    """
    stale: list[str] = []
    for layer in ("会话记忆", "交接", "画像"):
        d = root / layer
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*.md")):
            if ".bak" not in f.name:
                stale.append(f.relative_to(root).as_posix())
    return stale


def warn_legacy(root: Path) -> list[str]:
    stale = legacy_residue(root)
    if stale:
        print(f"[WARN] 检出旧路径残渣 {len(stale)} 个（旧版引擎或旧文档按根级层目录写入，"
              f"两库索引不会收录）：")
        for s in stale:
            print(f"       - {s}")
        print("       处置：人工确认后按 `用户记忆库/会话记忆/`（会话记忆、画像）或 "
              "`工作记忆库/交接/`（交接）归位，再跑 index。")
    return stale


def cmd_index(args) -> int:
    root = Path(args.root)
    stale = warn_legacy(root)
    data = scan(root)
    lines = [
        "# 40-记忆 · 记忆库索引（自动生成，勿手改）",
        "",
        # ⚠️ 头部刻意**不含时间戳**：这段内容要拿去做「与磁盘逐字比较」的幂等判据，
        #    掺入任何随时间变化的字段（如 now()）会让该判据恒假 ⇒ 每次运行都重写 + 堆 .bak
        #    （2026-10-16 实测：一日内累积 9 个 .bak；同仓 gen_skill_index.py 的指纹亦刻意
        #     不含 mtime —— 同一口径）。最后重建时间看本文件 mtime 即可。
        "> 由 ai-workflow `memory_handoff.py index` 重建 ｜ 内容＝文件清单的纯函数（不含时间戳，清单不变则不重写）。",
        "> 分层规则：`<库>/<层>/<项目>/<日期>-<任务>.md`；项目名 = 任务工作区名；两库＝用户记忆库（记人）/ 工作记忆库（记活儿）。",
        "",
    ]
    for lib, kinds in ((USER_LIB, ("画像", "会话记忆")), (WORK_LIB, ("交接", "经验沉淀"))):
        lines.append(f"## {lib}")
        lines.append("")
        for kind_dir in kinds:
            if kind_dir == "画像":
                # 画像层无项目子目录，单独渲染（2026-10-27 补，此前整层不入索引）
                prof_files = data.get("画像", [])
                if not prof_files:
                    lines.extend((f"### 画像", "", "（暂无）", ""))
                    continue
                lines.extend((f"### 画像（{len(prof_files)}）", ""))
                for f in prof_files:
                    stem = f[:-3]
                    lines.append(f"- [[{LAYER_DIR['画像']}/{stem}\\|{stem}]]")
                lines.append("")
                continue
            groups = data.get(kind_dir, {})
            if not groups:
                lines.append(f"### {kind_dir}")
                lines.append("")
                lines.append("（暂无）")
                lines.append("")
                continue
            for proj, files in groups.items():
                lines.append(f"### {kind_dir} · {proj}（{len(files)}）")
                lines.append("")
                for f in files:
                    date = f[:10]
                    stem = f[:-3]
                    lines.append(
                        f"- {date} ｜ [[{LAYER_DIR[kind_dir]}/{proj}/{stem}\\|{stem[11:]}]]")
                lines.append("")
    legacy = data.get("存量平铺", [])
    if legacy:
        lines.append("## 存量平铺（2026-10-16 前，未分层，原位保留）")
        lines.append("")
        for f in legacy:
            stem = f[:-3]
            lines.append(f"- [[{LEGACY_DIR}/{stem}\\|{f}]]")
        lines.append("")
    if args.dry_run:
        print(f"[DRY] 索引将含：交接 {sum(len(v) for v in data.get('交接', {}).values())} 篇 ｜ "
              f"会话记忆 {sum(len(v) for v in data.get('会话记忆', {}).values())} 篇 ｜ "
              f"经验沉淀 {sum(len(v) for v in data.get('经验沉淀', {}).values())} 篇 ｜ "
              f"画像 {len(data.get('画像', []))} 篇 ｜ "
              f"存量 {len(legacy)} 篇")
        return 0
    dest = root / "00-记忆索引.md"
    new = "\n".join(lines) + "\n"
    if dest.exists() and read_exact(dest) == new:
        print(f"[OK] 索引无变化（内容相同，未重写）：{dest}")
        return 0
    b = backup_file(dest)
    with open(dest, "w", encoding="utf-8", newline="") as f:
        f.write(new)  # newline=""：生成物恒为 LF（与 会话记忆 存量行尾一致）
    print(f"[OK] 索引已重建：{dest}"
          + (f"（旧版备份 {b.name}）" if b else "（首建）"))
    return 0


def cmd_stats(args) -> int:
    root = Path(args.root)
    stale = legacy_residue(root)
    data = scan(root)
    handoff_n = sum(len(v) for v in data.get("交接", {}).values())
    memory_n = sum(len(v) for v in data.get("会话记忆", {}).values())
    legacy_n = len(data.get("存量平铺", []))
    correction = root / CORRECTION_FILE
    corr_lines = 0
    if correction.exists():
        corr_lines = sum(1 for ln in correction.read_text(encoding="utf-8").splitlines()
                         if ln.strip().startswith("|") and "---" not in ln)
    profile_dir = root / LAYER_DIR["画像"]
    profile = list(profile_dir.glob("*.md")) if profile_dir.is_dir() else []
    exp_n = sum(len(v) for v in data.get("经验沉淀", {}).values())
    scene_dir = root / LAYER_DIR["场景"]
    scene_n = (len([f for f in scene_dir.rglob("*.md") if f.name != "README.md"])
               if scene_dir.is_dir() else 0)
    out = {
        "root": str(root),
        "库": {USER_LIB: ["会话记忆", "问答记忆", "画像"],
               WORK_LIB: ["交接", "场景", "经验沉淀", "纠错账本"]},
        "交接": {"projects": len(data.get("交接", {})), "files": handoff_n},
        "会话记忆": {"projects": len(data.get("会话记忆", {})), "files": memory_n},
        "经验沉淀": {"projects": len(data.get("经验沉淀", {})), "files": exp_n},
        "场景": {"files": scene_n},
        "存量平铺": legacy_n,
        "纠错账本": {"exists": correction.exists(), "table_rows": corr_lines},
        "画像": [p.name for p in profile],
        "旧路径残渣": stale,
        "thresholds": {"会话记忆单项目": 10, "交接单项目": 10},
        "suggestions": [],
    }
    if memory_n + legacy_n >= 20 and not (root / INDEX_FILE).exists():
        out["suggestions"].append("记忆合计 ≥20 篇且无索引 ⇒ 跑 index 重建")
    for proj, files in data.get("交接", {}).items():
        if len(files) >= out["thresholds"]["交接单项目"]:
            out["suggestions"].append(f"交接/{proj} 已达 {len(files)} 篇 ⇒ 归属/归档回顾提案")
    if stale:
        out["suggestions"].append(
            f"检出旧路径残渣 {len(stale)} 个 ⇒ 按两库归位后重建索引")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def pull_sources(root: Path, kinds: list[str], project: str | None,
                 recent: int) -> list[tuple[str, str]]:
    """按分层取舍收集 (来源标识, 正文)。**只读**，不碰任何写面。

    流水层（交接／会话记忆）按项目取文件名序的最后 `recent` 篇（日期前缀 ⇒ 字典序＝时间序）；
    `recent <= 0` 表示不取。存量平铺层不导出 —— 它与索引重复，且属 2026-10-16 前的加神旧轨。
    """
    items: list[tuple[str, str]] = []
    for kind in kinds:
        if kind == "索引":
            p = root / INDEX_FILE
            if p.is_file():
                items.append(("40-记忆/00-记忆索引.md", read_exact(p)))
        elif kind == "画像":
            d = root / LAYER_DIR["画像"]
            if d.is_dir():
                for f in sorted(x for x in d.glob("*.md") if ".bak" not in x.name):
                    items.append((f"40-记忆/{LAYER_DIR['画像']}/{f.name}", read_exact(f)))
        else:
            base = root / LAYER_DIR[kind]
            if not base.is_dir():
                continue
            for pd in sorted(x for x in base.iterdir() if x.is_dir()):
                if project and pd.name != project:
                    continue
                files = sorted(f for f in pd.glob("*.md") if ".bak" not in f.name)
                take = files[-recent:] if recent > 0 else []
                for f in take:
                    items.append(
                        (f"40-记忆/{LAYER_DIR[kind]}/{pd.name}/{f.name}", read_exact(f)))
    return items


def render_pull(root: Path, kinds: list[str], project: str | None, recent: int,
                max_bytes: int) -> tuple[str, list[str], int]:
    """渲染快照正文（内容纯函数，不含时间戳）。返回 (全文, 被省略的来源, 纳入条数)。"""
    items = pull_sources(root, kinds, project, recent)
    blocks: list[tuple[str, str]] = []
    skipped: list[str] = []
    used = 0
    for ident, body in items:
        block = f"\n---\n\n> 来源：`{ident}`\n\n{body.strip()}\n"
        size = len(block.encode("utf-8"))
        if blocks and used + size > max_bytes:
            skipped.append(ident)
            continue
        blocks.append((ident, block))
        used += size
    payload = "\x00".join([str(root), ",".join(kinds), project or "*", str(recent),
                           *(b for _, b in blocks)]).encode("utf-8")
    fp = hashlib.sha256(payload).hexdigest()[:16]
    head = [
        "# 40-记忆 · 记忆库共享快照（自动生成，勿手改）",
        "",
        f"> 来源：`{root}` ｜ 生成：`memory_handoff.py pull` ｜ **只读导出**，写回一律走 `place`。",
        f"> 结构：用户记忆库（会话记忆 / 问答记忆 / 画像）＋ 工作记忆库（交接 / 经验沉淀 / 纠错账本）。",
        f"> 内容指纹：`sha256:{fp}` —— 只在**源正文或分层参数变化**时才变；头部不含时间戳，"
        "故同输入复跑不重写（与 `index` 的幂等口径同源）。",
        f"> 覆盖：{', '.join(kinds)}（流水层每项目最近 {recent} 篇）｜ 纳入 {len(blocks)} 条"
        f" ｜ 省略：{('、'.join(skipped) + f'（超 {max_bytes} 字节预算）') if skipped else '无'}。",
        "> ⛔ 本文件含本机绝对路径与用户做事方式，属派生缓存：**不得推入任何 git 仓**，"
        "删除可随时由 `pull` 重建。",
    ]
    return "\n".join(head) + "\n" + "".join(b for _, b in blocks) + "", skipped, len(blocks)


def cmd_pull(args) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"[ERR] 40-记忆 根不存在：{root}")
        return 2
    kinds = [k.strip() for k in args.kinds.split(",") if k.strip()]
    bad = [k for k in kinds if k not in PULL_KINDS]
    if not kinds or bad:
        print(f"[ERR] --kinds 只能是 {list(PULL_KINDS)} 的逗号组合，收到 {args.kinds!r}")
        return 2
    out = Path(args.out)
    ro, oo = str(root.resolve()), str(out.resolve())
    # 写面守卫：导出通路不得变成第二条写面（README 边界：写面严格限 place）
    if oo == ro or oo.startswith(ro + os.sep):
        print(f"[ERR] --out 落在 40-记忆 区内（{oo}）⇒ 拒绝。共享快照是**只读导出**，"
              f"写回 40-记忆 只能走 `place`")
        return 2
    text, skipped, n = render_pull(root, kinds, args.project, args.recent, args.max_bytes)
    if n == 0:
        # 空源拒绝：宁可不写，也不把「没取到」洗成「记忆板是空的」
        print(f"[ERR] 未取到任何源条目（--root {root} ／ --kinds {kinds} ／ "
              f"--project {args.project!r}）⇒ 拒绝写空快照")
        return 2
    if args.dry_run:
        print(f"[DRY] 将写快照：{out}（{len(text.encode('utf-8'))} 字节，纳入 {n} 条，"
              f"省略 {len(skipped)} 条）")
        return 0
    same = out.is_file() and read_exact(out) == text
    if same:
        print(f"[OK] 快照无变化（内容相同，未重写）：{out}")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"{out.name}.tmp-{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)  # newline=""：生成物恒为 LF（与 index/place 同口径）
    os.replace(tmp, out)  # 原子替换：不留半写文件
    # 派生缓存不堆 .bak（同 index 头部注释的实测教训：一日内 9 个 .bak）
    print(f"[OK] 共享快照已导出：{out}")
    print(f"     纳入 {n} 条 ｜ 省略 {len(skipped)} 条 ｜ 字节 {out.stat().st_size}")
    return 0


def cmd_backup(args) -> int:
    p = Path(args.file)
    b = backup_file(p)
    if b is None:
        print(f"[ERR] 文件不存在：{p}")
        return 2
    print(f"[OK] 已备份：{b}")
    return 0


def cmd_selftest(_args) -> int:
    fails: list[str] = []
    with tempfile.TemporaryDirectory(prefix="mh-selftest-") as td:
        root = Path(td)
        # fixture 1：合法交接 → place 成功
        good = root / "src-good.md"
        good.write_text(
            "# 交接｜样例（2026-10-16）\n\n## 一、本次工作的内容\n\n做了 A。\n\n"
            "## 二、结果\n\n产出 B。\n\n## 三、后续事项\n\n下一步 C。\n",
            encoding="utf-8")
        rc = cmd_place(argparse.Namespace(
            root=str(root), src=str(good), kind="handoff", project="样例项目",
            task="样例任务", date="2026-10-16", time="1200", dry_run=False))
        if rc != 0:
            fails.append("fixture1 合法交接 place 应 rc=0")
        dest = root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1200-样例任务.md"
        if not dest.is_file():
            fails.append("fixture1 产物未落位")

        # fixture 2（阴性对照）：缺「后续」节 → 必须 rc=1 且不落位
        bad = root / "src-bad.md"
        bad.write_text("# 交接\n\n## 一、本次工作的内容\n\nX\n\n## 二、结果\n\nY\n",
                       encoding="utf-8")
        rc2 = cmd_place(argparse.Namespace(
            root=str(root), src=str(bad), kind="handoff", project="样例项目",
            task="坏样例", date="2026-10-16", time="1200", dry_run=False))
        if rc2 != 1:
            fails.append(f"fixture2 缺节应 rc=1，实得 {rc2}")
        if (root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1200-坏样例.md").exists():
            fails.append("fixture2 非法内容不应落位")

        # fixture 3：五段式会话记忆合法
        m = root / "src-mem.md"
        m.write_text(
            "# 会话记忆｜样例\n\n## 一、任务与结果\nA\n\n## 二、关键决策与理由\nB\n\n"
            "## 三、用户的偏好信号\nC\n\n## 四、未决事项\nD\n\n## 五、重要事实与来源\nE\n",
            encoding="utf-8")
        rc3 = cmd_place(argparse.Namespace(
            root=str(root), src=str(m), kind="memory", project="样例项目",
            task="样例记忆", date="2026-10-16", time="1201", dry_run=False))
        if rc3 != 0:
            fails.append("fixture3 合法五段 place 应 rc=0")

        # fixture 4：幂等覆盖 → 旧版备份存在
        rc4 = cmd_place(argparse.Namespace(
            root=str(root), src=str(m), kind="memory", project="样例项目",
            task="样例记忆", date="2026-10-16", time="1201", dry_run=False))
        baks = list((root / LAYER_DIR["会话记忆"] / "样例项目").glob("*.bak-*"))
        if rc4 != 0 or not baks:
            fails.append("fixture4 二次 place 应成功且产生 .bak 备份")

        # fixture 5：index 幂等（连跑两次第二次报无变化）+ 含条目
        rc5 = cmd_index(argparse.Namespace(root=str(root), dry_run=False))
        rc6 = cmd_index(argparse.Namespace(root=str(root), dry_run=False))
        idx = root / INDEX_FILE
        if rc5 != 0 or rc6 != 0 or not idx.is_file():
            fails.append("fixture5 index 连跑两次应 rc=0 且产出索引")
        if idx.is_file() and "样例任务" not in idx.read_text(encoding="utf-8"):
            fails.append("fixture5 索引应含样例条目")

        # fixture 6：stats 输出合法 JSON
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc7 = cmd_stats(argparse.Namespace(root=str(root)))
        try:
            json.loads(buf.getvalue())
        except Exception:
            fails.append("fixture6 stats 输出应为合法 JSON")

        # fixture 7（回归守卫）：落位必须**逐字节保真** —— 不注入 CRLF。
        # 背景：初版用 write_text 默认参数，Windows 上静默把 LF 转 CRLF（2026-10-16 实测踩中）；
        # 夹具源文件也须显式 newline=""，否则夹具自身变 CRLF ⇒ 恒等比较变成空转（假绿）。
        src7 = root / "src-lf.md"
        with open(src7, "w", encoding="utf-8", newline="") as f:
            f.write("# 交接｜行尾样例\n\n## 一、内容\nA\n\n## 二、结果\nB\n\n## 三、后续\nC\n")
        rc8 = cmd_place(argparse.Namespace(
            root=str(root), src=str(src7), kind="handoff", project="样例项目",
            task="行尾保真", date="2026-10-16", time="1202", dry_run=False,
            no_fm=True))   # 这条只验行尾保真，故关掉契约块（加块后整文件必然不等于源）
        dest7 = root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1202-行尾保真.md"
        if rc8 != 0:
            fails.append("fixture7 行尾保真 place 应 rc=0")
        elif dest7.read_bytes() != src7.read_bytes():
            fails.append("fixture7 落位应逐字节保真（禁行尾转换：源 LF ⇒ 产物 LF）")

        # fixture 8：同日同任务、异时间 ⇒ 必须 WARN（防「想更新却静默新增」）；同名同时间走更新（.bak）
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc9 = cmd_place(argparse.Namespace(
                root=str(root), src=str(src7), kind="handoff", project="样例项目",
                task="行尾保真", date="2026-10-16", time="1203", dry_run=False))
        if rc9 != 0:
            fails.append("fixture8 异时间 place 应 rc=0")
        if "WARN" not in buf2.getvalue():
            fails.append("fixture8 同日同任务异时间应打印 WARN（防静默重复）")

        # fixture 14：默认落位自带契约块，且**去掉首块后正文逐字节相同**（只动头部）
        rc14 = cmd_place(argparse.Namespace(
            root=str(root), src=str(src7), kind="handoff", project="样例项目",
            task="带块样例", date="2026-10-16", time="1206", dry_run=False))
        dest14 = root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1206-带块样例.md"
        if rc14 != 0 or not dest14.is_file():
            fails.append("fixture14 默认 place 应 rc=0 且落位")
        else:
            blk, rest = fm_split_block(dest14.read_text(encoding="utf-8"))
            if blk is None:
                fails.append("fixture14 默认落位应自带契约块")
            elif rest != src7.read_text(encoding="utf-8"):
                fails.append("fixture14 加块后正文必须逐字节不变")
            else:
                first = blk.splitlines()[1] if len(blk.splitlines()) > 1 else ""
                if not first.startswith("id: mem-handoff-2026-10-16-1206-带块样例"):
                    fails.append(f"fixture14 id 行不符：{first!r}")

        # fixture 15：二次 place 不叠加 —— 拿已带契约块的产物当草稿再落一次
        # （同一文件既当 src 又当 dest：块已在 ⇒ 必须原样沿用，不出现第二块）
        src15 = root / "src-already.md"
        blk14, rest14 = fm_split_block(dest14.read_text(encoding="utf-8")) \
            if dest14.is_file() else (None, "")
        src15.write_text((blk14 or "") + rest14, encoding="utf-8")
        rc15 = cmd_place(argparse.Namespace(
            root=str(root), src=str(src15), kind="handoff", project="样例项目",
            task="已带块", date="2026-10-16", time="1204", dry_run=False))
        dest15 = root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1204-已带块.md"
        got15 = dest15.read_text(encoding="utf-8") if dest15.is_file() else ""
        if rc15 != 0 or got15.count("\nid: mem-") != 1:
            fails.append(f"fixture15 二次 place 不应叠加第二块（实得 {got15.count(chr(10)+'id: mem-')} 个 id）")

        # fixture 16：草稿带无 id 的外来块 → 外来字段逐字保留，契约段在前
        src16 = root / "src-foreign.md"
        src16.write_text("---\ntags: [交接]\n项目: 样例项目\n---\n"
                         "# 交接｜外来块样例\n\n## 一、内容\nA\n\n## 二、结果\nB\n\n## 三、后续\nC\n",
                         encoding="utf-8")
        rc16 = cmd_place(argparse.Namespace(
            root=str(root), src=str(src16), kind="handoff", project="样例项目",
            task="外来块", date="2026-10-16", time="1205", dry_run=False))
        dest16 = root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1205-外来块.md"
        got16 = dest16.read_text(encoding="utf-8") if dest16.is_file() else ""
        if rc16 != 0 or "tags: [交接]" not in got16 or "项目: 样例项目" not in got16:
            fails.append("fixture16 外来 frontmatter 字段应逐字保留")
        if got16 and got16.index("---", 4) > got16.index("tags:"):
            fails.append("fixture16 外来字段应落在契约段之后")

        # fixture 17：place --link 写进契约块，且落在 provenance 之前（契约字段序）
        rc17 = cmd_place(argparse.Namespace(
            root=str(root), src=str(src7), kind="handoff", project="样例项目",
            task="带链接", date="2026-10-16", time="1207", dry_run=False,
            link=["derived_from:mem-handoff-2026-10-16-1206-带块样例",
                  "refines:mem-record-2026-10-16-1206-带块样例"]))
        dest17 = root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1207-带链接.md"
        got17 = dest17.read_text(encoding="utf-8") if dest17.is_file() else ""
        if rc17 != 0 or got17.count("- {rel:") != 2:
            fails.append(f"fixture17 --link 应写进 2 条（实得 {got17.count('- {rel:')}）")
        if got17 and not (got17.index("links:") < got17.index("provenance:")):
            fails.append("fixture17 links 块应在 provenance 之前（与 build_frontmatter 同序）")
        if got17 and "derived_from" not in got17:
            fails.append("fixture17 关系名丢了")

        # fixture 18：--link 非法关系要硬拒，且**不落位**（不能留半个文件）
        src18 = root / "src-badlink.md"
        src18.write_text(src7.read_text(encoding="utf-8"), encoding="utf-8")
        buf18 = io.StringIO()
        with contextlib.redirect_stdout(buf18):
            rc18 = cmd_place(argparse.Namespace(
                root=str(root), src=str(src18), kind="handoff", project="样例项目",
                task="坏链接", date="2026-10-16", time="1208", dry_run=False,
                link=["覆盖:mem-x"]))
        dest18 = root / LAYER_DIR["交接"] / "样例项目" / "2026-10-16-1208-坏链接.md"
        if rc18 != 2:
            fails.append(f"fixture18 非法关系应 rc=2，实得 {rc18}")
        if dest18.exists():
            fails.append("fixture18 校验失败时不得落位（不允许半个文件）")

        # fixture 9–13：pull 只读导出轨（分层取舍 / 幂等 / 阴性对照 / 写面守卫 / 空源与越界拒绝）
        kb = root / "kb"
        (kb / LAYER_DIR["画像"]).mkdir(parents=True)
        (kb / LAYER_DIR["交接"] / "样例项目").mkdir(parents=True)
        with open(kb / LAYER_DIR["画像"] / "做事方式.md", "w", encoding="utf-8", newline="") as f:
            f.write("# 画像｜做事方式\n\n- 2026-10-16 测试条目\n")
        with open(kb / "00-记忆索引.md", "w", encoding="utf-8", newline="") as f:
            f.write("# 索引\n\n- 样例\n")
        for hhmm in ("1200", "1201", "1202"):
            with open(kb / LAYER_DIR["交接"] / "样例项目" / f"2026-10-16-{hhmm}-样例任务.md",
                      "w", encoding="utf-8", newline="") as f:
                f.write(f"# 交接\n\n## 内容\nA{hhmm}\n\n## 结果\nB\n\n## 后续\nC\n")
        snap = root / "snapshot.md"

        def pull_ns(**kw):
            base = dict(root=str(kb), out=str(snap), kinds="画像,索引,交接",
                        project=None, recent=2, max_bytes=200_000, dry_run=False)
            base.update(kw)
            return argparse.Namespace(**base)

        buf3 = io.StringIO()
        with contextlib.redirect_stdout(buf3):
            rc10 = cmd_pull(pull_ns())
        snap_text = snap.read_text(encoding="utf-8") if snap.is_file() else ""
        if rc10 != 0 or "内容指纹" not in snap_text or "测试条目" not in snap_text:
            fails.append("fixture9 pull 应 rc=0 且快照含指纹行与画像正文")
        taken = sum(1 for hhmm in ("1200", "1201", "1202")
                    if f"2026-10-16-{hhmm}-样例任务" in snap_text)
        if taken != 2:
            fails.append(f"fixture9 流水层应按 --recent 2 只取最近两篇，实取 {taken}")

        mtime_a = snap.stat().st_mtime_ns if snap.is_file() else 0
        buf4 = io.StringIO()
        with contextlib.redirect_stdout(buf4):
            rc11 = cmd_pull(pull_ns())
        if rc11 != 0 or "无变化" not in buf4.getvalue():
            fails.append("fixture10 同输入复跑应报「无变化未重写」（幂等）")
        if snap.is_file() and snap.stat().st_mtime_ns != mtime_a:
            fails.append("fixture10 幂等复跑不得改动快照文件（mtime 变了＝真重写过）")
        if list(root.glob("snapshot.md.bak-*")):
            fails.append("fixture10 派生缓存不得堆 .bak")

        # 阴性对照：翻一个字节 ⇒ 指纹必须变、必须重写（证明幂等判据不是恒真）
        with open(kb / LAYER_DIR["画像"] / "做事方式.md", "w", encoding="utf-8", newline="") as f:
            f.write("# 画像｜做事方式\n\n- 2026-10-16 测试条目X\n")
        buf5 = io.StringIO()
        with contextlib.redirect_stdout(buf5):
            rc12 = cmd_pull(pull_ns())
        if rc12 != 0 or "无变化" in buf5.getvalue():
            fails.append("fixture11 阴性对照：源变 1 字节后 pull 必须重写")
        if snap.is_file() and snap.stat().st_mtime_ns == mtime_a:
            fails.append("fixture11 阴性对照：源变 1 字节后快照 mtime 必须变化")

        rc13 = cmd_pull(pull_ns(out=str(kb / "in.md")))
        if rc13 != 2 or (kb / "in.md").exists():
            fails.append("fixture12 写面守卫：--out 落进 40-记忆 内必须 rc=2 且不写文件")

        rc14 = cmd_pull(pull_ns(kinds="交接", project="不存在项目"))
        rc15 = cmd_pull(pull_ns(kinds="纠错账本"))
        if rc14 != 2:
            fails.append("fixture13 空源必须拒绝（不得把「没取到」洗成空快照）")
        if rc15 != 2:
            fails.append("fixture13 --kinds 越界必须 rc=2")

        # fixture 19：备份保留策略 —— 只清「标准时间戳」，保留最近 N 个
        bt = root / "bak-target.md"
        bt.write_text("v1\n", encoding="utf-8")
        for i, stamp in enumerate(("20260101-000000", "20260102-000000", "20260103-000000",
                                   "20260104-000000", "20260105-000000", "20260106-000000")):
            (root / f"bak-target.md.bak-{stamp}").write_text(f"old{i}\n", encoding="utf-8")
        hand = root / "bak-target.md.bak-20260107-090000-手工"  # 非标准后缀：不得删
        hand.write_text("manual\n", encoding="utf-8")
        removed = _prune_backups(bt, 5)
        if len(removed) != 1 or "20260101-000000" not in removed[0].name:
            fails.append(f"fixture19 应只删最旧 1 个标准备份，实删 {[f.name for f in removed]}")
        if not hand.exists():
            fails.append("fixture19 非标准后缀（手工备份）不得被清理")
        # 端到端：backup_file 自身也走保留策略（新建一个当前时间戳的备份 ⇒ 7 个标准里删 2）
        backup_file(bt)
        left = sorted(f.name for f in root.glob("bak-target.md.bak-*"))
        if len(left) != 6:  # 5 标准 + 1 手工
            fails.append(f"fixture19 backup_file 后应剩 5 标准 + 1 手工，实得 {left}")
        if not any(".bak-" in n and n[-15:-9].isdigit() for n in left):
            fails.append("fixture19 应保留最新时间戳的备份")
        # keep<=0 ⇒ 不清理
        if _prune_backups(bt, 0):
            fails.append("fixture19 keep<=0 时必须不清理")

    if fails:
        print("[FAIL] selftest：")
        for f in fails:
            print(f"  - {f}")
        return 1
    print("[OK] selftest 全绿（19 组 fixture：合法×3 / 阴性对照×2 / 幂等×3 / JSON×1 / "
          "行尾保真×1(--no-fm) / 防重复 WARN×1 / 条目契约×3 / 写面守卫×1 / 空源与越界拒绝×1 / "
          "links 写入与拒收×2）")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="memory_handoff —— ai-workflow 记忆写入与交接引擎")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("place", help="落位一篇交接/会话记忆")
    p.add_argument("--kind", required=True, choices=sorted(KIND_DIR), help="选择要写入的记忆类别")
    p.add_argument("--project", required=True, help="项目名=任务工作区名")
    p.add_argument("--task", required=True, help="任务短名（用作文件名主体）")
    p.add_argument("--src", required=True, help="内容 md 路径")
    p.add_argument("--root", default=str(DEFAULT_ROOT), help="记忆目录根路径，默认使用知识库的 40-记忆")
    p.add_argument("--date", default=None, help="YYYY-MM-DD（缺省今天）")
    p.add_argument("--time", default=None, help="HHMM（缺省当前）")
    p.add_argument("--dry-run", action="store_true", help="预览操作，不写入文件")
    p.add_argument("--no-fm", dest="no_fm", action="store_true",
                   help="不写条目契约 frontmatter（默认写；仅在逐字节比对等场合关掉）")
    p.add_argument("--link", action="append", metavar="REL:ID",
                   help="追加一条条目关系，可重复（如 derived_from:mem-handoff-...）；"
                        f"rel 须为 {'/'.join(FM_RELATIONS)}")
    p.set_defaults(func=cmd_place)

    for name, fn, helptext in (
        ("index", cmd_index, "重建 00-记忆索引.md"),
        ("stats", cmd_stats, "输出统计 JSON"),
    ):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--root", default=str(DEFAULT_ROOT), help="记忆目录根路径，默认使用知识库的 40-记忆")
        sp.add_argument("--dry-run", action="store_true", help="预览操作，不写入文件")
        sp.set_defaults(func=fn)

    pl = sub.add_parser("pull",
                        help="只读导出共享快照（内容指纹幂等；写面不碰 40-记忆）")
    pl.add_argument("--root", default=str(DEFAULT_ROOT), help="记忆目录根路径，默认使用知识库的 40-记忆")
    pl.add_argument("--out", required=True, help="快照落点（必须落在 --root 之外）")
    pl.add_argument("--kinds", default=",".join(PULL_DEFAULT_KINDS),
                    help=f"逗号组合，取值限 {list(PULL_KINDS)}")
    pl.add_argument("--project", default=None, help="只导该项目的流水层")
    pl.add_argument("--recent", type=int, default=PULL_RECENT_DEFAULT,
                    help="流水层每项目取最近 N 篇（≤0 为不取）")
    pl.add_argument("--max-bytes", type=int, default=PULL_MAX_BYTES_DEFAULT, help="限制拉取的记忆正文预算，单位为字节")
    pl.add_argument("--dry-run", action="store_true", help="预览操作，不写入文件")
    pl.set_defaults(func=cmd_pull)

    sb = sub.add_parser("backup", help="备份指定文件")
    sb.add_argument("--file", required=True, help="需要备份的记忆文件路径")
    sb.set_defaults(func=cmd_backup)

    st = sub.add_parser("selftest", help="自测（含阴性对照）")
    st.set_defaults(func=cmd_selftest)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
