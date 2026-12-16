# -*- coding: utf-8 -*-
# [自研工具] loop_auto.py
# 名称：loop_auto.py
# 用途：按 trace 硬事实推导「哪些步骤应启用步骤级 loop」，输出可粘贴的 YAML 片段
# 适用场景：长任务/大工作量执行中，某步反复失败或多轮重试仍未达标时；改判据后回归
# 作者：ai-workflow 自研（loop 自动启用验证 2026-12-05）
# 仓库：https://github.com/Garvin666/ai-workflow-tools/blob/main/scripts/loop_auto.py
"""loop 自动启用的**建议器**（v4.51.0）。

定位：`checks.py plan` 的 `_check_loop` 负责**发现**（命中即 WARN）；本脚本负责
**给出可直接落地的配置片段**。它**不写 plan.yaml** —— 计划是人与人审的契约，
脚本自动改计划等于绕过规划环节；而且 plan.yaml 带大量注释，YAML 往返序列化会全部丢掉。

判定口径直接取自 `aiwf.domain.trace.loop_trigger_hits`（直接 import，不复制阈值），
避免「同一物理量两处常量」。

用法：
  python scripts/loop_auto.py <plan.yaml>           # 人读建议
  python scripts/loop_auto.py <plan.yaml> --json    # 机器读
退出码：0 = 正常（无论有无建议）；2 = 用法/读文件失败。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from aiwf.contracts.specs import (  # noqa: E402
    LOOP_AUTO_KEY, LOOP_EXEMPT_KEY, LOOP_KEY,
)
from aiwf.domain.plan_helpers import (  # noqa: E402
    _loop_auto_cfg, _task_dir,
)
from aiwf.domain.trace import (  # noqa: E402
    loop_trigger_hits, read_records,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _load(plan_path: Path) -> dict:
    import yaml
    return yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}


def scan(plan_path: Path) -> list[dict]:
    obj = _load(plan_path)
    meta = obj.get("meta") or {}
    steps = [s for s in (obj.get("steps") or []) if isinstance(s, dict)]
    auto = _loop_auto_cfg(meta.get("循环配置"))
    recs = read_records(_task_dir(plan_path) / "trace.jsonl")
    covered = {str(s.get("id", "?")) for s in steps if s.get(LOOP_KEY)}
    exempt = {str(s.get("id", "?")) for s in steps
              if isinstance(s.get(LOOP_EXEMPT_KEY), str) and str(s.get(LOOP_EXEMPT_KEY)).strip()}
    done = {str(s.get("id", "?")) for s in steps
            if str(s.get("状态", "") or "").strip() == "完成"}

    out = []
    for s in steps:
        sid = str(s.get("id", "?"))
        if sid in covered or sid in exempt or sid in done:
            continue
        hits = loop_trigger_hits(recs, sid, auto, len(steps))
        if hits:
            out.append({"id": sid, "reasons": hits,
                        "验证方式": s.get("验证方式", ""),
                        "做什么": s.get("做什么", "")})
    return out


def _snippet(item: dict) -> str:
    sig = str(item.get("验证方式") or "").strip()
    if not sig:
        sig = "<本步的外部可执行验证命令>"
    return (
        f"    循环:\n"
        f"      达标信号: \"{sig}\"\n"
        f"      达标退出码: 0\n"
        f"      最大轮数: 3\n"
        f"      说明: \"{item['reasons'][0]}\""
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="按 trace 硬事实推导应启用 loop 的步骤")
    ap.add_argument("plan", help="plan.yaml 路径")
    ap.add_argument("--json", action="store_true", help="输出 JSON（机器读）")
    args = ap.parse_args()

    p = Path(args.plan)
    if not p.exists():
        print("[ERROR] 找不到 %s" % p, file=sys.stderr)
        return 2
    try:
        hits = scan(p)
    except Exception as e:                       # noqa: BLE001
        print("[ERROR] 解析失败：%s: %s" % (type(e).__name__, e), file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
        return 0

    if not hits:
        print("[ OK ] 未命中自动启用条件（或已启用/已豁免/已完成）")
        print("       提示：计划步数 < 门槛、或 trace 无重试/失败记录时，本脚本不产建议。")
        return 0

    print("[WARN] %d 个步骤建议启用 loop：" % len(hits))
    for it in hits:
        print("\n  步骤 %s —— %s" % (it["id"], it["做什么"] or "(无描述)"))
        for r in it["reasons"]:
            print("    · %s" % r)
        print("    可粘贴片段：")
        for ln in _snippet(it).splitlines():
            print("    " + ln)
    print("\n  或写豁免（说明为何本步不需要逐轮收敛）：")
    print('    %s: "该步……"' % LOOP_EXEMPT_KEY)
    print("\n  ⚠️ 本脚本**不改 plan.yaml**：请人审后手工粘贴（YAML 往返会丢注释）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
