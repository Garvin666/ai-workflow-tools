# -*- coding: utf-8 -*-
# [自研工具] loop_selftest.py
# 名称：loop_selftest.py
# 用途：为 ai-workflow 步骤级 loop 门禁提供可复跑正控与阴性对照
# 适用场景：修改 loop 配置校验、trace --round 或末轮达标证据判据后回归
# 作者：ai-workflow 自研（loop 自动启用验证 2026-12-05）
# 仓库：https://github.com/Garvin666/ai-workflow-tools/blob/main/scripts/loop_selftest.py
"""步骤级 loop 判据的可复跑用例（v4.50.0）。

设计口径与 checkpoint_selftest.py 一致：纯标准库 + pyyaml；沙盒建在系统临时目录；
PASS / FAIL / SKIP 严格分开；每条用例打印实际判定，坏判据必被阴性对照撞红。

用法：python scripts/loop_selftest.py
退出码：0 = 全部符合预期；1 = 有用例不符；2 = 环境不满足（缺 pyyaml）。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import sys
import tempfile
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from aiwf.application.commands import cmd_trace
from aiwf.validation.loop import check_loop

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

LABEL = "meta.循环配置 合法"
SIGNAL = "python -m pytest tests/test_x.py -q"


def _plan(root: Path, loop: dict | None, status: str = "待办",
          n_steps: int = 1, exempt: str | None = None,
          auto: dict | None = None, auto_on_step: bool = False) -> Path:
    import yaml
    steps = []
    for i in range(1, n_steps + 1):
        st = {
            "id": i,
            "做什么": "跑可判定验证",
            "验证方式": SIGNAL,
            "状态": status if i == 1 else "待办",
            "交付物": f"out{i}.txt",
        }
        if i == 1 and loop is not None:
            st["循环"] = dict(loop)
        if i == 1 and exempt is not None:
            st["循环豁免"] = exempt
        if i == 1 and auto_on_step:
            # 模拟「步骤级 循环 块里写自动启用」——块内配置，不是步骤顶层
            st.setdefault("循环", {"达标信号": SIGNAL})
            st["循环"]["自动启用"] = {"开关": True}
        steps.append(st)
    meta = {
        "任务": "loop 自测",
        "工作区根": str(root),
        "创建时间": "2026-11-28 14:30",
        "任务层级": "L2",
        "验证信号": "本脚本全绿",
    }
    if auto is not None:
        meta["循环配置"] = auto
    obj = {"meta": meta, "steps": steps}
    p = root / "plan.yaml"
    p.write_text(yaml.safe_dump(obj, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


def _trace(root: Path, rows: list[dict]) -> None:
    import json
    if not rows:
        return
    (root / "trace.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n",
        encoding="utf-8",
    )


def _loop_rows(n: int, outcome: str = "ok", cmd: str = SIGNAL) -> list[dict]:
    return [
        {"ts": "2026-11-28 14:30", "step": "1", "action": "loop", "round": i + 1,
         "cmd": cmd, "result": "原始输出摘要", "outcome": outcome}
        for i in range(n)
    ]


def _retry_rows(n: int, retries: int | None = None, outcome: str = "fail") -> list[dict]:
    """构造 `action=retry` 行（v4.51.0 自动启用的证据面）。"""
    out = []
    for i in range(n):
        r = {"ts": "2026-11-28 14:30", "step": "1", "action": "retry",
             "result": "摘要", "outcome": outcome}
        if retries is not None:
            r["retries"] = retries
        out.append(r)
    return out


def _run(root: Path, plan: Path, key: str = "合法") -> str:
    import yaml
    obj = yaml.safe_load(plan.read_text(encoding="utf-8"))
    diagnostics = check_loop(obj.get("meta") or {}, obj.get("steps") or [], plan)
    for diag in diagnostics:
        st, item, note = diag.as_tuple()
        if key == "自动":
            if "自动启用" in item:
                return st
        elif item in (LABEL, "meta.循环配置"):
            return st
    return "(缺该项)"


def _detail(root: Path, plan: Path, key: str = "自动") -> tuple[str, str]:
    """取该项的（状态, 理由串）—— 只断状态不够：A 命中时 B 即使死代码也照样 WARN。"""
    import yaml
    obj = yaml.safe_load(plan.read_text(encoding="utf-8"))
    diagnostics = check_loop(obj.get("meta") or {}, obj.get("steps") or [], plan)
    for diag in diagnostics:
        st, item, note = diag.as_tuple()
        if key == "自动":
            if "自动启用" in item:
                return st, note
        elif item in (LABEL, "meta.循环配置"):
            return st, note
    return "(缺该项)", ""


def _case(tag: str, root: Path, plan: Path, want: str, key: str = "合法") -> bool:
    got = _run(root, plan, key)
    hit = got == want
    print("[%s] %s：实际=%s 期望=%s" % ("PASS" if hit else "MISS", tag, got, want))
    return hit


def main() -> int:
    ap = argparse.ArgumentParser(description="步骤级 loop 门禁的可复跑用例：正控与阴性对照")
    ap.parse_args()
    try:
        import yaml  # noqa: F401
    except ImportError:
        print("[ERROR] 缺 pyyaml", file=sys.stderr)
        return 2

    missed = 0
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)

        r = base / "c1"
        r.mkdir()
        missed += not _case("无 loop 块 → SKIP", r, _plan(r, None), "SKIP")

        r = base / "c2"
        r.mkdir()
        cfg = {"达标信号": SIGNAL, "最大轮数": 3}
        missed += not _case("合法配置 → OK", r, _plan(r, cfg), "OK")

        r = base / "c3"
        r.mkdir()
        p = _plan(r, cfg, status="完成")
        _trace(r, _loop_rows(2))
        missed += not _case("完成态末轮 ok → OK", r, p, "OK")

        r = base / "c4"
        r.mkdir()
        missed += not _case("最大轮数=0 → FAIL", r, _plan(r, {"达标信号": SIGNAL, "最大轮数": 0}), "FAIL")

        r = base / "c5"
        r.mkdir()
        missed += not _case("缺达标信号 → FAIL", r, _plan(r, {"最大轮数": 2}), "FAIL")

        r = base / "c6"
        r.mkdir()
        missed += not _case("恒真信号 → FAIL", r, _plan(r, {"达标信号": "exit 0"}), "FAIL")

        r = base / "c7"
        r.mkdir()
        p = _plan(r, cfg, status="完成")
        _trace(r, _loop_rows(4))
        missed += not _case("超轮数 → FAIL", r, p, "FAIL")

        r = base / "c8"
        r.mkdir()
        p = _plan(r, cfg, status="完成")
        _trace(r, _loop_rows(2, outcome="fail"))
        missed += not _case("完成态无 ok → FAIL", r, p, "FAIL")

        r = base / "c9"
        r.mkdir()
        p = _plan(r, cfg, status="完成")
        _trace(r, _loop_rows(2, cmd="echo fake"))
        missed += not _case("cmd 与信号不符 → FAIL", r, p, "FAIL")

        r = base / "c10"
        r.mkdir()
        p = _plan(r, None)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = cmd_trace(p, "1", "loop", SIGNAL, "摘要", None, False, round_no=0)
        hit = rc == 2 and not (r / "trace.jsonl").exists()
        print("[%s] --round 0 → rc=2 且不落盘：实际=%s 期望=True" % ("PASS" if hit else "MISS", rc))
        missed += not hit

        # —— v4.51.0 自动启用 ——
        r = base / "c11"
        r.mkdir()
        p = _plan(r, None, n_steps=8)
        _trace(r, _retry_rows(3, retries=3))
        missed += not _case("8 步·重试耗尽未启 loop → WARN", r, p, "WARN", key="自动")

        r = base / "c12"
        r.mkdir()
        p = _plan(r, None, n_steps=8)
        missed += not _case("8 步·无失败信号 → SKIP", r, p, "SKIP", key="自动")

        r = base / "c13"
        r.mkdir()
        p = _plan(r, None, n_steps=3)
        _trace(r, _retry_rows(3, retries=5))
        missed += not _case("3 步·短任务门槛 → SKIP", r, p, "SKIP", key="自动")

        r = base / "c14"
        r.mkdir()
        p = _plan(r, None, n_steps=8, exempt="该步需整体重跑一次，不逐轮收敛")
        _trace(r, _retry_rows(3, retries=3))
        missed += not _case("8 步·有豁免理由 → SKIP", r, p, "SKIP", key="自动")

        r = base / "c15"
        r.mkdir()
        missed += not _case("达标信号 `|| true` → FAIL", r,
                            _plan(r, {"达标信号": "pytest -q || true"}), "FAIL")

        r = base / "c16"
        r.mkdir()
        missed += not _case("自动启用阈值越界 → FAIL", r,
                            _plan(r, None, n_steps=8, auto={"自动启用": {"单步重试阈值": 0}}), "FAIL")

        r = base / "c17"
        r.mkdir()
        missed += not _case("豁免理由为占位符 → FAIL", r,
                            _plan(r, None, n_steps=8, exempt="无"), "FAIL")

        r = base / "c18"
        r.mkdir()
        missed += not _case("步骤级写自动启用 → FAIL", r,
                            _plan(r, {"达标信号": SIGNAL}, auto_on_step=True), "FAIL")

        # c19：分支 B 独立隔断。刻意**不给 retries** —— 否则 A 与 B 同时命中，
        # B 即使是死代码，断言也只会看到 WARN 就绿（「标题比判据强」的典型形态）。
        r = base / "c19"
        r.mkdir()
        p = _plan(r, None, n_steps=8)
        _trace(r, _retry_rows(2, retries=None))
        st, note = _detail(r, p)
        hit = st == "WARN" and "连续失败" in note and "重试已达" not in note
        print("[%s] 8 步·仅连续失败（无 retries）→ WARN(连续失败)：实际=%s 理由=%s"
              % ("PASS" if hit else "MISS", st, note[:60]))
        missed += not hit

        # c20：该步已有合法 `循环` 块 ⇒ covered 抑制。证据与 c11 同等强度，
        # 唯一差别是「已启用 loop」—— 只差这一个变量才算对照。
        r = base / "c20"
        r.mkdir()
        p = _plan(r, cfg, n_steps=8)
        _trace(r, _retry_rows(3, retries=3))
        st, note = _detail(r, p)
        hit = st == "SKIP" and "无待判步骤" in note
        print("[%s] 8 步·该步已启 loop → SKIP(无待判)：实际=%s 理由=%s"
              % ("PASS" if hit else "MISS", st, note[:60]))
        missed += not hit

    total = 20
    print("\n=== 结果：%d/%d 符合预期 ===" % (total - missed, total))
    return 0 if missed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
