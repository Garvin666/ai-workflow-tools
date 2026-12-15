# -*- coding: utf-8 -*-
"""[自研工具] aiwf.contracts.specs —— 判据常量单一事实源（v5.0.0）。

从 `scripts/checks_core.py` 常量块下沉而来（不复制第二份字面量）：
  · `checks_core.py` 仍在模块顶层 `from aiwf.contracts.specs import *` 转出，
    既有 `from checks_core import *` / 显式导入面保持不变；
  · 下划线名字（声明块标记、单元格正则）由 `checks_core` 显式 import 同名转出。
  · `results`（诊断累积列表）与 `VALID_TRACE_OUTCOMES`（依赖 `aiwf.domain.trace`）
    留在 `checks_core.py`，不在本模块。

仓库：https://github.com/Garvin666/ai-workflow-skill/blob/main/scripts/aiwf/contracts/specs.py
"""
import re
from pathlib import Path

DEFAULT_SKILL_DIR = Path.home() / ".workbuddy" / "skills" / "ai-workflow"
TEMPLATE_FIELDS = (
    "task_type",
    "confirmed_at",
    "workspace",
    "goal",
    "inputs",
    "deliverable",
    "acceptance",
    "constraints",
    "research",
)
PLAN_META_REQUIRED = ("任务", "验证信号", "工作区根")
PLAN_STEP_REQUIRED = ("做什么", "验证方式", "状态", "交付物")
VALID_STATUS = ("待办", "进行中", "完成", "受阻", "熔断")
VALID_FUSE = ("正常", "已熔断")
VALID_CAPABILITY = ("知识", "算力", "事实", "手脚")
VALID_TRIGGER = ("R1", "R2", "R3", "R4", "R5", "R6")
VALID_MODEL_TIERS = ("strong", "mid", "cheap", "default")
VALID_REFLECT_TRIGGER = ("T1", "T2", "T3")
VALID_TERMINATION = ("升级返修复查", "触发熔断", "升级用户决策", "重规划R")
LOOP_KEY = "循环"
LOOP_META_KEY = "循环配置"
LOOP_MAX_ROUNDS_DEFAULT = 3
LOOP_MAX_ROUNDS_CAP = 10
LOOP_TAUTOLOGIES = frozenset({"true", ":", "exit 0", "echo ok", ": ok", "t1", "t2", "t3"})
# v4.51.0：长任务/大工作量的**自动启用**判定。
#   ⚠️ 口径先摆正：loop 解决的是「一次跑不对、需多轮收敛」，**不是「耗时长」**。
#     耗时长该走 `检查点`（v4.47.0 断点续跑）；把「时长」当 loop 唯一触发条件会造出
#     「跑得慢就多跑几轮」的空转。故核心判据是**收敛困难**（重试耗尽、连续失败），
#     时长只作**可选辅助**（默认阈值 0 = 关闭，因为本机无真实 duration 分布可标定；
#     凭空设默认值会得到「恒不触发」或「恒误触发」的判据，两者都比没有更坏）。
LOOP_AUTO_KEY = "自动启用"
LOOP_EXEMPT_KEY = "循环豁免"
LOOP_AUTO_DEFAULTS = {
    "开关": True,
    # 计划规模门槛：少于该步数视为短任务，整段不判（短任务开 loop 是纯浪费）
    "最小步骤数": 6,
    # 与 `meta.反思重试配置.最大重试次数=3` 同源推导：用掉 2 次仍不 ok ⇒ 不是单次偏差
    "单步重试阈值": 2,
    # 一次失败可能是抖动，连续两次说明有系统性偏差
    "连续失败轮数": 2,
    # 0 = 不按时长判（默认关闭，理由见上）
    "单步时长阈值_ms": 0,
}
LOOP_AUTO_RANGES = {
    "最小步骤数": (1, 100),
    "单步重试阈值": (1, 20),
    "连续失败轮数": (1, 10),
    "单步时长阈值_ms": (0, 86_400_000),
}
# 恒真信号的正则补充：字面枚举挡不住 `pytest -q || true` / `make; exit 0` 这类伪装。
#   ⚠️ 只认「结尾」且前面是 `||` 或 `;` —— `make test && echo ok` 是成功后打印，不是恒真。
LOOP_TAUTOLOGY_RE = re.compile(r"(?:\|\||;)\s*(?:true|:|exit\s+0)\s*$", re.IGNORECASE)
# 豁免理由的占位符：全匹配才算空话（理由正文里出现「无」不该被判空）
LOOP_EXEMPT_PLACEHOLDER = re.compile(
    r"\s*(?:无|暂无|没有|N/?A|n/?a|TODO|todo|XXX|xxx|待定|TBD|<[^>]*>|\{[^}]*\})\s*")
VALID_CATEGORY = ("chat", "code", "content")
# Git 提交类型（v4.6.0）：源规格 = `references/git-conventions.md` §3.2 + `references/data-model.md` §2.2
#   + `scripts/git_check.py` 的 `COMMIT_TYPES`（工具侧 —— 它要独立分发到 ai-workflow-tools，
#   故刻意不 import 本模块，于是形成**两处代码常量**；该漂移由 checks_parity 的「提交类型」
#   守卫项三源并集比对兜住）。
#   ⚠️ 扩展类型（chore/perf/test 等）须先经用户确认，再同步上述三处（见 git-conventions.md §3.2）。
VALID_COMMIT_TYPES = ("feat", "fix", "refactor", "docs")
# trace 事件行的「执行结果」（v4.47.0 / P2）：源规格 = `references/ops.md` 的
#   `执行结果取值：…` 行 + `references/data-model.md` 的 `| 执行结果 | 含义 |` 表
#   （两源并集比对由 checks_parity 的「执行结果」项兜住）。
#   ⚠️ 四态是**机器口径**：`result` 仍是自由文字（人读），本枚举只用于聚合统计
#   —— 把「月度协同健康度」从"数事件条数"变成"算成功率与重试率"。
#   ⚠️ 与「步骤状态」（待办/进行中/完成/受阻/熔断）**是不同物理量**：那个描述计划里的
#   位置，这个描述一次执行的结果；不得合并、不得互推（`blocked` ≠ `受阻` 的同义改写，
#   前者是一次事件被挡住，后者是计划里的一个步骤停在原地）。
DECISION_KEYS = ("决策点", "能力类", "依据", "选择")
REVISION_KEYS = ("触发", "变化", "时间")
MAX_REVISIONS = 3  # 超上限说明初始拆解有问题，应停下与用户重新对齐目标（非熔断）
SELFTOOL_KEYS = ("名称", "用途", "适用场景", "仓库链接")
SELFTOOL_PENDING = "待推送"
SELFTOOL_PLACEHOLDER = re.compile(r"[<>]|TODO|todo|XXX|xxx|\{|\}|待定|N/A")
FUSE_REPORT = "熔断报告.md"
FUSE_SECTIONS = ("触发条件", "已试路径", "卡点根因", "待决策选项", "复位条件")
REF_WHITELIST = {"plan.yaml", "Ledger.md", "memory/YYYY-MM-DD.md", "README.md",
                 # 用户级人格/记忆文件：按约定存在于 ~/.workbuddy/，不在技能目录内，不应按技能内引用校验
                 "USER.md", "MEMORY.md",
                 # 个人知识库 CLI（真实位置 ~/.workbuddy/kb/kb.py，同属用户级工具、不在技能目录内）。
                 # v4.8.0 学习模块起 references/ 多处按裸名引用它 ⇒ 补白名单的语义缺口，
                 # 而不是把文档措辞改歪去绕过检查（与 USER.md/MEMORY.md 同一处置，见 CHANGELOG v3.1.1 与 v4.6.0）
                 "kb.py",
                 # v4.54.0：母本仓历史档案路径（tasks/ 与 _archive/ 刻意排除在分发清单之外，
                 #   架构评估 §4；干净安装目录跑 `checks.py skill` 时这 4 条引用必然解析不到）。
                 #   精确登记而非加 `tasks/` 前缀 —— 前缀会把整个 tasks/ 下的断链一起放行。
                 "_archive/changelog.md",
                 "tasks/技能增强-ai-workflow-v4.6.0-2026-09-22/确认表.md",
                 "tasks/技能增强-ai-workflow-v3.0-2026-09-15/tmp/push_incremental.py",
                 "tasks/修复-gitignore同路径撞车-2026-09-17/口径更新待办.md"}
REF_EXTERNAL_PREFIXES = (".workbuddy/", ".scratch/", "历史数据集/", "backend/", "frontend/",
                         "indicators/", "daily_scheduler/", "tests/")
REF_PLACEHOLDER = re.compile(r"N{2,}|Y{2,}|M{2,}|D{2,}|<|>|\{|\}|xxx|XXX")
REF_PATTERN = re.compile(r"`([A-Za-z0-9_./\u4e00-\u9fff-]+\.(?:md|yaml|py|ps1))`")
# v4.53.0：`INFRA_EXCEPTIONS` / `SCOPE_AUTH_KEY` 定义处已迁至 `aiwf/domain/scope.py`
#   （顶部已 import 旧名；此处不再写第二份字面量 —— 同一物理量只留一处定义）。
SCOPE_HINT = ("（相对路径以 --base 为基准，故越界只可能来自绝对路径或 `..` 上跳；"
              "确需在工作区根之外产出时，须先取得用户**当次**授权并登记 `meta.越界授权`）")
MARKS = {"OK": "[ OK ]", "FAIL": "[FAIL]", "SKIP": "[SKIP]", "WARN": "[WARN]"}
SELFTOOL_MARKERS = ("[自研工具]", "[自研技能]")
CODE_EXT = (".py", ".ps1", ".sh", ".bat", ".js", ".ts")
_DECL_BEGIN = "<!-- ai-workflow:category-decl:begin -->"
_DECL_END = "<!-- ai-workflow:category-decl:end -->"
_SEP_CELL = re.compile(r"^:?-{2,}:?$")
_BARE_CELL = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,20}$")
CATEGORY_SOURCES = ("SKILL.md", "references/*.md", "assets/*.md", "assets/*.yaml")
# 入口手册体量预算（v4.19.0）：**软预算**，只报 WARN、永不 FAIL。
#   为什么是软预算：体量偏大属「可维护性」问题，不是「正确性」问题；判 FAIL 会把「手册偏大」
#   与「交付物有缺陷」划等号，而本仓既有纪律是新判据**先量影响面再定分级**（参见 v4.3.0 三条
#   判据的分级理由，以及 v3.5.0「噪音的结局是判据被整体绕过」的教训）。
#   ⚠️ 本常量是该阈值的**唯一口径源**：`references/skill-hygiene.md` 第 6 条只引用它、不复制数值
#   （本仓硬约定第 4 条：同一物理量的判据出现两处即为不符合）。
#   取值依据（2026-11-25 重定）：实测轨迹 125 086 B（2026-10-07）→ 155 347 B（2026-10-11 峰值）
#   → 127 606 B（2026-10-20 主干瘦身）→ 129 882 B（2026-11-25）。
#   ⚠️ 原阈值 160 KiB（163 840 B）**高于历史峰值 155 347 B**，自 v4.19.0 起从未触发过一次 ——
#   这是一条「存在但恒 OK」的判据（效率调研 2026-11-25 实测结论）。本次改为两级：
#     · 软预算 140 KiB：留约 10% 正常增量余量，超出只 WARN（仍是可维护性提示，不阻断）
#     · 硬上限 160 KiB：超过即 FAIL。取历史峰值 + 3%，意味着「回到无约束时代的水平」才阻断
SKILL_MD_BUDGET_BYTES = 140 * 1024   # 143 360 B  软预算 → WARN
SKILL_MD_HARD_BYTES = 160 * 1024     # 163 840 B  硬上限 → FAIL
STAGE2_STEP_RE = re.compile(r"方案评审|候选方案|方案对比|对比表|备选方案")
STAGE2_SIGNAL_RE = re.compile(r"(≥|>=|不少于|至少)\s*2|2\s*个\s*(候选|方案|备选)|方案\s*[AB一二]|候选\s*[AB]|横向对比|双跑")
STAGE4_EXT = (".docx", ".xlsx", ".pdf", ".pptx")
STAGE4_SIGNAL_RE = re.compile(r"口径|一致性|估算|写回|读回|office_io|交叉核对|抽\s*2\s*处|抽两处|抽查|脱敏")
IRREVERSIBLE_HINT = ("推送", "发布", "上线", "删除", "清空", "force", "覆盖写",
                     "对外发送", "生产配置", "迁移", "回滚", "重建")
ENTRY_KEY = "入口判定"
ENTRY_REQUIRED = ("category", "distribution", "confidence", "dimensions", "ambiguity", "route_hint")
ENTRY_DIMS = ("D1", "D2", "D3", "D4", "D5")
METHOD_KEY = "方法选用"
METHOD_REQUIRED = ("gap_class", "candidates", "needs_tool", "confidence", "route_hint")
METHOD_GAP_CLASSES = ("知识", "算力", "事实", "手脚")
METHOD_SAMPLE_BAND = 0.95
# v4.5.0：retrieval-judge（检索·快判）—— 与上组同构；契约见 references/retrieval-judge.md
RETRIEVAL_KEY = "检索判定"
RETRIEVAL_REQUIRED = ("source_class", "candidates", "needs_retrieval", "confidence", "route_hint")
RETRIEVAL_SOURCE_CLASSES = ("本地资产", "历史留痕", "知识库", "技能手册", "联网")
RETRIEVAL_SAMPLE_BAND = 0.95
# v4.7.0：homework-judge（模式选用 · 快判）—— 与上组同构；契约见 references/homework-judge.md
#   ⚠️ `HOMEWORK_MODES` 是「**模式选用**」枚举，与 `VALID_CATEGORY`（**主类**三态）是**两个物理量** ——
#     二者字形相近但语义无关（一个是"这次产出什么"，一个是"要不要叠加作业模式"），
#     **不得合并、不得互相推导**；口径守卫「作业模式」项与 data-model.md 镜像同源。
#   机检落点：`checks.py plan` 检查项 18（结构合法 + `needs_homework` 派生字段自洽，缺省 WARN、
#     填写则非法即 FAIL）、检查项 19（抽样人审指路，只 WARN）；口径守卫见 `checks.py skill`。
HOMEWORK_KEY = "作业判定"
HOMEWORK_REQUIRED = ("mode", "distribution", "confidence", "dimensions", "ambiguity", "route_hint")
HOMEWORK_MODES = ("作业题", "讲解题", "非作业")
HOMEWORK_DIMS = ("W1", "W2", "W3", "W4", "W5")
HOMEWORK_SAMPLE_BAND = 0.95
# v4.8.0：learning-judge（学习信号 · 快判）—— 与上组同构；契约见 references/learning-judge.md
#   ⚠️ `LEARNING_KINDS` 是「**学习类型**」枚举，与 `VALID_CATEGORY`（主类三态）、
#     `HOMEWORK_MODES`（模式三态）、`VALID_CAPABILITY`（能力四态）**都是不同的物理量** ——
#     它答的是"这次有什么值得学"，**不得合并、不得互推**；口径守卫「学习类型」项与
#     references/data-model.md 镜像、scripts/judges.json 模板同源（三源并集比对）。
#   ⚠️ `无` 是合法取值（表示"本任务无可学信号"），**但不得参与 `A+B` 组合** —— 那是确定性非法。
#   机检落点：`checks.py plan` 检查项 20（结构合法 + `needs_learning` 派生字段自洽 + `无` 组合非法，
#     缺省 WARN、填写则非法即 FAIL）、检查项 21（抽样人审指路，只 WARN）；口径守卫见 `checks.py skill`。
LEARNING_KEY = "学习判定"
LEARNING_REQUIRED = ("kind", "distribution", "confidence", "dimensions", "ambiguity", "route_hint")
LEARNING_KINDS = ("偏好", "领域知识", "流程坑", "事实", "无")
LEARNING_DIMS = ("V1", "V2", "V3", "V4", "V5")
LEARNING_SAMPLE_BAND = 0.95
# v4.9.0：审美判据门禁（设计类产物的机器验收）—— 校验器与判据集随技能发行
#   ⚠️ 与四块快判（self/method/retrieval/homework/learning-judge）**不同族**：
#     快判做「识别」（判这属于哪一类，校准无法机器证明）；本项做「验收」
#     （判声明的东西有没有真跑、跑出来是不是 FAIL），**没有任何模型自填的置信度**。
#   触发信号（确定性）：本 plan 的**交付物**里出现 `.css` —— 这是「设计类产物」的机器可判信号，
#     不靠关键词、不靠 category（`content` 与 `code` 都会产出 css）。
#   · 缺省 → **WARN**（只在有 `.css` 交付物时提示）：向后兼容旧 plan、不追认历史计划。
#   · 填写 → 结构须合法（`产物类型` ∈ 枚举 / `产物` 为非空的、真实存在的 `.css` 列表 /
#     `判据集` 存在，省略则用技能自带的 `references/aesthetic-rubric.yaml`），
#     且 **checks.py 自己实跑校验器**并把 FAIL 当 FAIL —— **登记里的数字一律不采信**。
#     这条是本项的第一设计约束：自报计数是「静默失真」的高发面（技能内已有前例），
#     故判据不是「你登记了几个 FAIL」，而是「我实跑出来几个 FAIL」。
#   · `豁免` 是唯一出口（口径不适用时用）：**必须写理由**、逐条留痕打印；
#     且「豁免了但本次并没有 FAIL」会 WARN —— 防豁免项长期躺着变成橡皮图章。
#   · **渲染层是可选的第二入口（v1.2.1 / P3）**：`产物` 每项可为 `{路径, 渲染色}`；登记了
#     `渲染色`（geom JSON）就把 `--geom` 传给校验器，R1-R4（近乎对齐 / 兄弟尺寸 / 垂直韵律 /
#     几何重叠）才会**实跑**；没登记则这几条判 SKIP —— 届时要 WARN 明说「渲染层**未检测**，
#     不是通过」，绝不把「没测」并进「已通过」。取数器：`scripts/geom-probe.js`（页面侧、
#     只读 DOM；**v3 起节点带 `bgAlpha`**，R4 依赖该字段，缺则 R4 判 SKIP）。
#   机检落点：`checks.py plan` 检查项 22（`checks_judges._check_aesthetic`）。
AESTHETIC_KEY = "审美判据"
AESTHETIC_TOOL = "check_aesthetics.py"
AESTHETIC_RUBRIC_DEFAULT = "references/aesthetic-rubric.yaml"
AESTHETIC_PRODUCTS = ("ui", "ppt", "chart", "image")
AESTHETIC_REQUIRED = ("产物类型", "产物")
AESTHETIC_DESIGN_EXT = (".css",)
AESTHETIC_GEOM_KEY = "渲染色"
AESTHETIC_GEOM_EXT = (".json",)
AESTHETIC_PROBE = "geom-probe.js"
# v1.5.0：**声明刻度源** —— G12/G13（字号/时长刻度一致性）的声明侧令牌 CSS。
#   此前门禁调校验器时不带 scale ⇒ 这两条判据在常规跑批里**永远 SKIP**（= 挂不上去）。
#   登记本键后，门禁把 `--scale-from` 透给校验器，刻度层才真的跑起来。
#   下限约束与渲染色同构：**声明了就必须解析到位**（解析不到即 FAIL，不静默退回「未检测」）；
#   **没登记**则由「刻度层注记」明说「未检测，不是通过」。
AESTHETIC_SCALE_KEY = "声明刻度源"
AESTHETIC_SCALE_IDS = ("G12", "G13")
AESTHETIC_EXEMPT_PLACEHOLDER = ("待定", "无", "暂无", "tbd", "n/a", "na", "-", "—", "？", "?")

# v4.15.0：文风判据门禁（面向人阅读的散文正文的机器验收）—— 判据集与校验器随技能发行
#   ⚠️ 与**审美判据**（AESTHETIC_*）**同族但不同输入**：审美吃 `.css` 与渲染色；本项吃 `.md/.txt/.docx`
#     的**散文正文**。两者共用同一套三档纪律（PASS/FAIL/SKIP 严格分开、source 字段、豁免出口、阴性对照），
#     **互不替代、可同时命中**（PPT 讲稿正文两者都吃）。
#   ⚠️ 与七块 judge 的关系：本项是 `style-judge`（文风判别快判）的**验收层**。快判落 `meta.文风判定`；
#     本项只做两件事 —— ① 结构校验 ② **登记了产物就把 humanize_scan.py 实跑一遍**（登记数字不采信）。
#   触发信号（与审美判据的差异）：审美用「交付物后缀含 .css」做确定性触发；本项**不用后缀** ——
#     散文正文可以是 .md/.txt/.docx，也可内嵌在别的产物里，靠后缀会漏。改由 style-judge 自报
#     （`meta.文风判定` 是否登记）+ 结构校验。**代价：漏报（该登记没登记）机器抓不到** —— 如实登记此边界。
#   · 缺省 → **L2/层级不明判 FAIL、L1 出口汇一条 SKIP**（与检查项 13/14/16/18/20/23/24 同口径）。
#   · 填写 → 结构须合法，且 **checks.py 自己实跑校验器**并把 FAIL 当 FAIL —— **登记里的数字一律不采信**。
#   · `豁免` 是唯一出口：**必须写理由**、逐条留痕打印；「豁免了但本次并没有 FAIL」会 WARN（防橡皮图章）。
#   机检落点：`checks.py plan` 检查项 26（`checks_judges._check_humanize`）。
HUMANIZE_KEY = "文风判定"
HUMANIZE_TOOL = "humanize_scan.py"
HUMANIZE_RUBRIC_DEFAULT = "references/humanize-rubric.yaml"
HUMANIZE_VERDICTS = ("走去味", "只登记", "已达标", "不适用")
HUMANIZE_DIMS = ("S1", "S2", "S3", "S4", "S5")
HUMANIZE_REQUIRED = ("verdict", "distribution", "confidence", "dimensions",
                     "ambiguity", "route_hint", "needs_humanize", "适用范围")
HUMANIZE_TEXT_EXT = (".md", ".txt", ".docx")
HUMANIZE_EXEMPT_PLACEHOLDER = ("待定", "无", "暂无", "tbd", "n/a", "na", "-", "—", "？", "?")

# v4.10.0：任务产物清理登记（检查项 23）—— 由 scripts/cleanup_task.py 产出并回填。
#   「清理状态」与「步骤状态」（VALID_STATUS）是**不同物理量**：前者答"清理这件事的结果"，
#   后者答"步骤做到哪了"。字形相近但语义无关，**不得合并、不得互推**（口径守卫见 checks_parity）。
CLEANUP_KEY = "清理"
CLEANUP_REQUIRED = ("状态",)
CLEANUP_STATES = ("已清理", "无待清理项", "未完成", "已拒绝")
CLEANUP_MANIFEST_KEY = "清单"
CLEANUP_COUNT_KEYS = ("文件数", "字节数")

# v4.19.0：知识报告登记（检查项 27）—— 阶段 6 第 4 条（knowledge-report 技能链路）。
#   ⚠️ 与「清理」（必然适用）**不同**：知识报告是**条件性产出** —— 确无值得记的知识点时可合法不产出，
#     故首版取「**缺省 WARN**（可见但不阻断）＋ 填写须合法」的升格史标准口径（同检查项 22），
#     **刻意不设「L2 缺省即 FAIL」** —— 那会让全工作区（含他线）每个 L2 任务回溯判红，
#     并迫使空任务写橡皮图章。待真实数据检验后可升格为 FAIL（同 13/14/16/18/20/23/24/26 的路径）。
#   ⚠️ 归档硬约束（用户 2026-10-07 指定）：报告**只落** `<工作区根>/知识报告/<项目名>/<年-月>/` 一处。
#   ⚠️ 「知识报告状态」与「清理状态」「步骤状态」都是**不同物理量**，字形相近但语义无关，
#     **不得合并、不得互推**（口径守卫见 checks_parity；镜像锚 `| 知识报告状态 | 含义 |`）。
KNOWREP_KEY = "知识报告"
KNOWREP_REQUIRED = ("状态",)
KNOWREP_STATES = ("已出", "无知识点", "未完成", "已拒绝")
KNOWREP_PROJECT_KEY = "项目名"
KNOWREP_REPORT_KEY = "报告"
KNOWREP_REASON_KEY = "理由"
KNOWREP_ARCHIVE_ROOT = "知识报告"
SEDIMENT_TOKENS = ("沉淀", "复盘", "sediment", "metrics")
# v4.11.0：thinking-judge（思考板块 · 任务审计快判）—— 判「该不该按原样做」；契约见 references/thinking-panel.md
#   ⚠️ `THINKING_VERDICTS` 是「**裁决四态**」枚举，与 `VALID_CATEGORY`（主类三态）、`HOMEWORK_MODES`
#     （模式三态）、`VALID_CAPABILITY`（能力四态）、`RETRIEVAL_SOURCE_CLASSES`（源类五态）、
#     `LEARNING_KINDS`（学习类型五态）**都是不同的物理量** —— 它答的是"该不该按原样做"，
#     **不得合并、不得互推**（C9）。口径守卫「思考裁决」项与 data-model.md 镜像、
#     judges.json 的 thinking_judge.verdict_probe.criteria 同源（并集比对）。
#   ⚠️ `THINKING_VETO_AXES`（A1–A6）是**价值观否决轴**，**比裁决四态更该有守卫** —— 它是价值观判定的
#     核心枚举，且 A6（规避本模块自身，元轴）是最容易被漏的一项。口径守卫「思考否决轴」项与
#     data-model.md 镜像、judges.json 的 thinking_judge.veto_axis.criteria 同源。
#   ⚠️ 两条结构约束（内核 N2「底线不可加权稀释」的机检形态）：
#     · `拒绝` **不得作为 distribution 的键**（D7）—— 把否决层并进 softmax 是最危险的退化形式之一；
#     · `T5` **不得出现在 dimensions**（D9）—— 把否决层降格成维度分（与 D7 同源，堵另一条路）。
#   机检落点：`checks.py plan` 检查项 24（结构合法 + D1–D19 跨字段自洽；v4.14.0 起整段缺省在 **L2 判 FAIL**、L1 汇一条 SKIP；填写则非法即 FAIL）、
#     检查项 25（抽样人审指路，只 WARN）；口径守卫见 `checks.py skill`；跨格式阈值同源另有一条独立判据
#     （`checks_parity._check_thinking_band_source`）。
THINKING_KEY = "思考判定"
THINKING_REQUIRED = ("verdict", "distribution", "confidence", "dimensions", "veto", "amendments",
                     "ambiguity", "band", "needs_human_confirm", "main_judge", "laya", "route_hint")
THINKING_VERDICTS = ("接受", "修正", "澄清", "拒绝")
THINKING_DIST_KEYS = ("接受", "修正", "澄清")   # ⭐ `拒绝` 刻意缺席（D7）；顺序即 canonical
THINKING_VETO_AXES = ("A1", "A2", "A3", "A4", "A5", "A6")
THINKING_DIMS = ("T1", "T2", "T3", "T4")        # ⭐ 不含 T5（D9）
THINKING_BANDS = ("高", "中", "低")
THINKING_AXIS_EMPTY = ("", "无")               # triggered=false 时 axis 只允许这两个（D10，仅 A 侧）
THINKING_MAIN_JUDGES = ("A", "B")              # 定稿恒为 A；填 B ⇒ FAIL（D15，内核 N1）
THINKING_LAYASTATUS = ("ok", "degraded", "absent")
THINKING_PINNED_MODEL = "multilingual"         # C20：B 侧必须钉 multilingual；status=ok 时 model_key 须等于它（D16）
THINKING_VERDICT_PROBE = ("接受", "修正", "澄清", "拒绝")
THINKING_PROVENANCE = ("agent_seed", "user_spot_checked", "human_verified", "disputed")
THINKING_PROBE_KEYS = ("aux_probes", "verdict_probe")   # 旁证：只留痕，不得进 dimensions/distribution（D11）
THINKING_AUX_KEYS = ("scope_breach", "irreversible", "touches_credentials")
# 修正案的「越线性」二态（D3/D4/D18 与 `thinking_model.derive` rule 4/5 共用）——
#   授权内：全部修正项都在自主授权边界内 ⇒ rule 4 → 「修正」
#   触界  ：任一修正项越界（含 `越线性` 缺失/取值未知 —— 宁严不宽）⇒ rule 5 → 「澄清」+ needs_human_confirm
THINKING_AMEND_SIDES = ("授权内", "触界")
# ⭐ 阈值单一事实源（**拍板：乙·C 案**，2026-09-28）—— 指标是「**Noul 不确定带**」，本模块的 Python 侧唯一定义处。
#   · §10.2 第 7 项已定「`VETO_HIT` 与模糊带上界**必须恒等**」 ⇒ `VETO_HIT` 由本常量**下标派生**而非重复写字面量，
#     **结构上不给两处漂移的机会**（若将来要单独抬高否决线，必须先改这条决定并拆常量，不得就地改一个字面量）。
#   · 「模糊带下界」在一次读数里取 `THINKING_NUOL_BAND[0]` —— **不得**再命名一个新常量（§3.4 的实现约束），
#     否则即重造当年被移除的 `NUOL_MID_BAND` 漂移面。
#   · `judges.json` 的 `thinking_judge.thresholds.ambiguity_band` 是它的**受校验镜像**，由
#     `checks_parity._check_thinking_band_source` 强制逐值相等（跨格式同源；`guard_constants.py` 走 AST 够不到 JSON）。
#   · 字段名不得共用：「模糊」与「疑似违规」是两个物理量，故 `ambiguity` 与 `veto.suspect` **不得**互相代用。
THINKING_NUOL_BAND = (0.35, 0.65)
VETO_HIT = THINKING_NUOL_BAND[1]

# =============================================================================
# v4.21.0：豁免粒度矩阵 —— 把 `_tier_is_l1` 的**二元全局开关**细化为**字段级适用性**
#   背景（方案《升级方案-ai-workflow效率提升-2026-10-07》§1.2）：`_tier_is_l1` 一个开关
#   同时控制 8 个判定字段的豁免 ⇒ 「该记的不记」（声明 L1 即全豁免，真缺字段也被并进
#   那条 SKIP，降噪降成静音）与「不该记的也要记」（L2 一律要，纯 code 任务也得写作业/
#   文风判定，填「不适用」才过关）**两侧都错**。
#
# ⚠️⭐ 三条防滥用约束（每条都对应一种**不报错**的失效，缺任一即fail-open）：
#   1. **必须产 SKIP**，不得静默 return —— 否则该字段从报告里彻底消失，
#      这正是 `_absent` docstring 警告的「不是沉默」的反面（既不 FAIL 也不 SKIP）。
#   2. **必须校验客观依据**（`_decl_matches_evidence`），不能只认自述串。
#   3. **不得与 `_tier_is_l1` 合并进 `flush_absent` 聚合** —— 汇进那条就分不清
#      「不适用」与「已登记欠账」，又回到靠汇总语判断的老问题。
# =============================================================================

# 存量豁免台账：只登记「**需要但历史上没做**」的已知欠账，**不追认、不编造**。
#   ⚠️ 与 L1 出口**性质不同、不得合并**：L1 是「本来就不需要」，本台账是「需要但没做」。
#     合并就等于回到「降噪降成静音」。故台账缺省判**独立 SKIP（带字段名 + 依据）**。
LEGACY_EXEMPT_KEY = "存量豁免"
LEGACY_EXEMPT_LIST_KEY = "任务"
LEGACY_EXEMPT_FIELDS_KEY = "缺失字段"
LEGACY_EXEMPT_BASIS_KEY = "依据"
LEGACY_EXEMPT_DATE_KEY = "登记时间"
LEGACY_EXEMPT_FILE = "legacy_exemptions.json"     # 相对 scripts/，与本模块同目录
LEGACY_EXEMPT_ROOT_FIELDS = (LEGACY_EXEMPT_LIST_KEY, LEGACY_EXEMPT_FIELDS_KEY,
                             LEGACY_EXEMPT_BASIS_KEY, LEGACY_EXEMPT_DATE_KEY)

# 字段适用性矩阵：声明「本任务该字段不适用」，**缺省 = 现行行为（一律要）**，保证老plan 语义不变。
FIELD_EXEMPT_KEY = "字段适用性"
FIELD_EXEMPT_VERDICT = "不适用"
FIELD_EXEMPT_BASIS_KEY = "不适用依据"

# ⭐⭐ **可豁免字段白名单只有 3 个** —— 这是本设计最重要的**限制**，不是遗漏。
#   方案 §3.4 自己指出：8 个字段里「有一半其实不适合字段级豁免」，因为
#   `_decl_matches_evidence` **查不到客观依据**（执行者自己声明，无机器可核的事实）。
#   按 MEMORY 纪律「查不到客观依据，正确处置是**关掉豁免通道**，而不是放宽校验」——
#   若给它们开通道，`_field_exempt` 立刻退化成「声明一句即永久免判」的**自证回路**，
#   正是护栏 G4 要堵的那个洞。
#   ⇒ 收益上限因此砍掉约一半（方案 §5 第 3 条已预警「可能让收益缩水」）。
#     **不降低质量优先于降本**；这是刻意的取舍，不是待办。
FIELD_EXEMPTABLE = (
    HUMANIZE_KEY,     # 文风判定：依据 =入口判定.category ∈ {chat, code}（SKILL.md 阶段 0 第 1.5 步）
    HOMEWORK_KEY,     # 作业判定：依据 = 入口判定.category == content 且非作业三判据
    RETRIEVAL_KEY,    # 检索判定：依据 = steps[].验证方式 无检索类信号
)
# 显式列出**不可豁免**的字段（fail-closed）—— 登记它们是为了让「为什么不能豁免」可机器核对，
#   而不是靠「没在白名单里」这种隐式推断（隐式推断无法区分「漏配」与「故意关闭」）。
FIELD_EXEMPT_BLOCKED = (ENTRY_KEY, METHOD_KEY, LEARNING_KEY, CLEANUP_KEY, THINKING_KEY)

# 语义键 → `_absent` 用的 item 名。**刻意不用 item 名字符串前缀**：
#   实测「文风判定」的 FAIL 项名是`文风判定`（**不带 `meta.` 前缀**，见 `_check_humanize`），
#   而其余七项是 `meta.xxx` ⇒ 按前缀匹配会**静默漏掉文风判定**。
#   ⇒台账与豁免矩阵一律按**语义键**索引，此映射是唯一转换点。
LEGACY_EXEMPT_ITEM_NAMES = {
    ENTRY_KEY: "meta.入口判定",
    METHOD_KEY: "meta.方法选用",
    RETRIEVAL_KEY: "meta.检索判定",
    HOMEWORK_KEY: "meta.作业判定",
    LEARNING_KEY: "meta.学习判定",
    THINKING_KEY: "meta.思考判定",
    HUMANIZE_KEY: HUMANIZE_KEY,          # ⚠️ 刻意无前缀（见上）
    CLEANUP_KEY: "meta.清理",
}
# ⭐ 置信分档（A 侧语义，C19）—— 阈值表**只对 A 侧定义**；`band = f(confidence)` 由 D19 守同源。
#   ⚠️ 原设计文档只「命名」了这两个常量却从未给值（§7.27 登记的「声明了从未定义」形态），在此补值。
THINKING_SAMPLE_BAND = (0.70, 0.95)   # (下界, 自采信上界)：<0.70 或 ambiguity ⇒ 低；0.70–0.95 ⇒ 中；≥0.95 ⇒ 高
THINKING_GOLD_MIN_ANNOTATED = 3       # D12：`anchors_fitted=true` 所需的**人工标**样本下限（≥ 条）

_TRACE_HINT = ("补救：每步执行后 `checks.py trace <plan> --step <id> --action <摘要>`；"
               "收尾 `checks.py metrics <plan> --finalize`")
PLAT_MODULES = {
    "fcntl": "POSIX", "termios": "POSIX", "pty": "POSIX", "pwd": "POSIX", "grp": "POSIX",
    "syslog": "POSIX", "resource": "POSIX", "readline": "POSIX", "crypt": "POSIX",
    "msvcrt": "Windows", "winreg": "Windows", "_winreg": "Windows", "winsound": "Windows",
    "win32api": "Windows", "win32con": "Windows", "pywin32": "Windows", "pythoncom": "Windows",
}
PLAT_ATTRS = {
    "os.setsid": "POSIX", "os.fork": "POSIX", "os.forkpty": "POSIX", "os.openpty": "POSIX",
    "os.killpg": "POSIX", "os.waitpid": "POSIX", "os.wait": "POSIX", "os.getpgid": "POSIX",
    "os.setpgid": "POSIX", "os.getuid": "POSIX", "os.getgid": "POSIX", "os.setuid": "POSIX",
    "os.mkfifo": "POSIX", "os.mknod": "POSIX", "os.execv": "POSIX", "os.execve": "POSIX",
    "os.nice": "POSIX", "signal.SIGKILL": "POSIX", "signal.SIGCHLD": "POSIX", "signal.SIGQUIT": "POSIX",
    "ctypes.windll": "Windows", "ctypes.WinDLL": "Windows", "ctypes.OleDLL": "Windows",
    "ctypes.wintypes": "Windows",
}
PLAT_ABS_PATHS = ("/usr/bin/", "/usr/local/", "/var/run/", "/etc/", "/bin/", "/proc/")  # platform-check:allow（本判据自身的规则表，不是真实路径依赖）
PLAT_ALLOW_TOKEN = "platform-check:allow"
