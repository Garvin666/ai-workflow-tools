# -*- coding: utf-8 -*-
"""契约读取层：`assets/contracts/*.json` 的唯一加载入口（纯标准库，无外部依赖）。"""
from __future__ import annotations

import json
from pathlib import Path

CONTRACT_DIR = Path(__file__).resolve().parents[3] / "assets" / "contracts"


class ContractError(Exception):
    """契约缺失或不可解析（调用方应 fail-closed，不得静默降级）。"""


def contract_path(name: str) -> Path:
    return CONTRACT_DIR / name


def load(name: str) -> dict:
    """读取一份 JSON 契约；不存在/坏 JSON 抛 ContractError。"""
    p = contract_path(name)
    if not p.is_file():
        raise ContractError(f"契约缺失：{p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ContractError(f"契约不可解析 {p.name}：{type(exc).__name__}: {exc}")
    if not isinstance(data, dict):
        raise ContractError(f"契约顶层须为对象：{p.name}")
    return data
