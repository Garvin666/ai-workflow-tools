# -*- coding: utf-8 -*-
"""范围规则常量（v4.53.0 / 架构评估 P2-2）：gate.py 的稳定口径源。

**存在意义**：`gate.py` 此前为取 `INFRA_EXCEPTIONS` / `SCOPE_AUTH_KEY` 按文件路径
动态加载**整个 `checks.py` CLI**（连带 checks_core / parity / judges / cmds 与
PyYAML 延迟导入等加载面）—— 运行时闸门只需要两个纯常量。本模块**零外部依赖**
（只有两个常量、不 import 任何模块），`gate.py` 按路径直接加载本文件；
缺失/坏文件时沿用既有拒绝策略（fail-closed，不退回自带副本）。

兼容面：`checks_core` 仍 `from aiwf.domain.scope import ...` 导出旧名，
`checks.py` 的 `from checks_core import *` 与 `guard_constants.py` 口径不变。
"""
INFRA_EXCEPTIONS = (
    "/.workbuddy/skills/",
    "/.workbuddy/binaries/python/envs/ai-workflow/",
    "/.workbuddy/cache/ai-workflow/",
)
SCOPE_AUTH_KEY = "越界授权"
