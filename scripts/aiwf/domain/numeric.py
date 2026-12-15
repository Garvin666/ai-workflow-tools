# -*- coding: utf-8 -*-
"""纯领域数值/文件辅助（v4.53.0 / 架构评估 P2-4：跨文件同 AST 重复去重）。

放置在此处的函数此前在多个脚本里逐字相同（AST 相同且 ≥6 行）：
  · `softmax`：homework_model.py / thinking_model.py 的 `_softmax`（数值稳定化 softmax）；
  · `sha256`：archive_tasks.py / cleanup_task.py 的同名摘要函数。
按「同一物理量单一实现」收口到 domain 层（仅标准库，无外部依赖）。
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path


def softmax(scores: dict, tau: float) -> dict:
    """数值稳定化的 softmax（减 max 不改变结果，只防溢出）。"""
    m = max(scores.values())
    exps = {k: math.exp((v - m) / tau) for k, v in scores.items()}
    total = sum(exps.values()) or 1.0
    return {k: v / total for k, v in exps.items()}


def sha256(path: Path) -> str:
    """整文件 sha256（1 MiB 分块，避免大文件吃满内存）。"""
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
