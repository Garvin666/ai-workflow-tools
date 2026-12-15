# -*- coding: utf-8 -*-
"""aiwf 内部包（v4.52.0 / 架构评估 P1-3）。

分层约定：`contracts/`（稳定契约读取）← `domain/`（纯规则）← `validation/`（校验编排）
← `application/`（应用服务/命令编排）；`adapters/` 放外部 I/O 适配。内部模块不是公开 CLI，
不要求出现在 `references/ops.md` / `SKILL.md` 的脚本登记表；顶层遗留入口继续兼容导出。
"""
