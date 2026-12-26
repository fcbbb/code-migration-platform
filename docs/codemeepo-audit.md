# CodeMeepo 架构符合性审计 · 2026-12-26

**结论：不能按改良图的多 Agent 协作与经验演化系统验收。** 有可执行的 Python 同语言迁移控制器、真实容器检查路径和可选模型接口。可执行不等于实际调用；调用不等于产物被采纳；自报完成不等于验收。此次有真实本地测试进程和 Docker 证据，没有可关联到本提交的真实模型端到端证据。未改业务实现或测试，未运行外部模型。性能基准、优化及相应循环均按要求暂缓，不计缺失。

## 查阅方式与证据等级

基线 `branch2` / `e648d09a7878204f646ca76cb570b9b22282a277`。本地 [论文](../2610.34633v1%20%281%29.pdf) 12 页全文按页提取阅读（含图表文字，非逐像素检查），SHA-256 `8c9619a4d560a5ad2d627837daae00546dffd4f7567dde85b09852edf42dfc1a`；[原图](../codemeepo_component_workflow2.drawio.png) `f9c0792faba890f28ae2e7d3e7b84d9fc1ba511ae50190d1aec00b0a9fba6b24`；[实施计划](codemeepo_migration_plan.md#L7-L20) 1–211 行。附件未纳入 Git。以下四份附表是矩阵的一部分，沿各表的入口缩写展开调用链；分册的“未运行”指静态审阅阶段，本节之后的复测记录优先。测试编号仅在分册内使用。

|需求节点及原始依据|实际执行、能力分级、默认开关、缺口、测试与验收索引|
|---|---|
|图 0A/B/C、Analyzer，1A，1B 对齐；论文 pp.3–6；计划 82–107、147–151|[准备、独立契约、参考、规划、骨架与对齐](audit-preparation.md#L14-L56)|
|图 1B 各裁决、回补、终验、修复、交付、恢复；论文 Fig.2、式 6、III-E；计划 123–151、159–173|[控制器、Validator、证据消费与复验](audit-control.md#L5-L57)|
|图 Translator、论文 III-A/B、IV-A 工具边界|[DSH 调用、模型与自主工具循环](audit-dsh.md)|
|图 0C、1A、1B-D、2 回流；计划 98–104、153–157|[共性组件抽取、发布、检索、迁移经验](audit-library.md)|

状态口径：**完整实现且经过真实验证**须有对应能力的实际执行证据，本次没有整项模型角色达到；**已实现但未经真实验证**指路径成立，缺真实场景证据；**部分实现**指只满足部分义务；**简化替代**指用另一种低能力机制完成近似任务；**未实现**限定于所审路径明确定义的能力；**无法确认**指证据不足，尤其历史模型运行；**按要求暂缓**只用于指定性能项。L0 替身/预设，L1 算法，L2 固定模型请求，L3 自主工具，L4 自主规划执行反馈修复，L5 多 Agent 协作演化。分级对象是节点，不叠加分值。骨架桩是中间产物，不把生成器误标 L0；确定性路由符合论文要求，不能为升级等级而改成模型裁决。

## 原始要求与实际权力

论文 §II C1 是构建，C2 是预先固定的独立可执行契约，C3 是冻结范围内每项有实质实现；G 自编测试不是 O。论文允许拆合，图和计划采用严格 1:1；论文 Scoper 划里程碑，图改成删减建议、规划归 Planner；论文先审计再优先回补，图先回补；图要求无优化也终验。论文 pp.7–9 的 Copilot/Burr、九项目结果和 Table III 工具次数均不是本项目证据。论文 p.10 也没有把 LLM 判断当作等价证明。

|角色|实际决策权与关键证据|状态和级别|
|---|---|---|
|Scoper|[oracle.py:135–151](../src/component_method/workspace/codemeepo/oracle.py#L135-L151) 草拟时按说明和路径提排除，不自行查源码；不控制最终范围|部分实现 L2|
|Analyzer|[review.py:37–50](../src/component_method/workspace/codemeepo/review.py#L37-L50) 受限摘要进模型，不是完整源码、依赖及测试巡检|部分实现 L2|
|Oracle Author|[oracle.py:154–225](../src/component_method/workspace/codemeepo/oracle.py#L154-L225) 在预设契约和驱动内提样例，不能自由设计执行环境；非自动判别可信测试|部分实现 L2|
|Planner|[controller.py:135–157](../src/component_method/workspace/codemeepo/controller.py#L135-L157) 先机械定计划，[review.py:63–81](../src/component_method/workspace/codemeepo/review.py#L63-L81) 再加步骤说明。模型改组依赖、映射及门禁的权力未实现|简化替代 L1+可选 L2|
|Reference Author|[review.py:51–62](../src/component_method/workspace/codemeepo/review.py#L51-L62) 可产出范例文字；无独立编译、运行及兼容证据|部分实现 L2|
|Translator|[controller.py:84–108](../src/component_method/workspace/codemeepo/controller.py#L84-L108) → [migration.py:50–108](../src/component_method/workspace/migration.py#L50-L108)；有工具后端路径，不代表本次产生过模型工具调用。里程碑选择与修复次数归控制器|工具路径已实现但未经真实验证；按能力上限 L3，不认定自主 L4|
|Validator|[checks.py:13–81](../src/component_method/workspace/codemeepo/checks.py#L13-L81) 不信模型自报；构建/单测退出码及样例进程观测不证明实际发现全部单测。独立执行有实测，模型根因诊断未实现|部分实现 L1|
|Parity|[planning.py:309–344](../src/component_method/workspace/codemeepo/planning.py#L309-L344) 结构检查；[review.py:84–115](../src/component_method/workspace/codemeepo/review.py#L84-L115) 可选逐文件判别，不提供显式跨文件联合语义审计|部分实现 L1+可选 L2|
|Distiller|[knowledge.py:216–279](../src/component_method/workspace/codemeepo/knowledge.py#L216-L279) 调用序列等长、单一替换且 AST 重写一致；不从复杂改造和多轮失败学习一般策略|简化替代 L1|

**主链边界。** [CLI:95–120](../src/component_method/workflow/workspace_migration.py#L95-L120) 默认 auto；[终端:134–147](../dsh/plugins/component-method-console/src/terminal.js#L134-L147) 显式命令和 [Web:618–623](../dsh/plugins/component-method-console/src/client/index.js#L618-L623) 状态展示/会话提示不同，后者不是直接运行按钮。会话工具 → [插件:287–350](../dsh/plugins/component-method-console/src/workspace.js#L287-L350) → CLI → [分派:173–177](../src/component_method/workspace/migration.py#L173-L177) → 控制分册 E。此段为 L1 参数转发、无自主工具或修复，外层会话模型不算内部角色。接线已实现但未经真实会话迁移验证；验收需分别从两端取同配置、实际 run_id 和最终摘要。`semantic_review` 默认关闭，`skeleton` 独立选择；显式开启前不能把 Analyzer、Planner 建议、参考生成和语义审计算成默认主链。无 selector 的完整用例集检查在 Parity 之前，缺口补后再走 final，不能仅按图的箭头宣称顺序一致。

**文件是否消费。** 见[控制分册](audit-control.md#L35-L39)。清单、分析和命中记录落盘不表示下游重新读了文件；反过来，内存传递也是真消费。组件在 [knowledge.py:153–213](../src/component_method/workspace/codemeepo/knowledge.py#L153-L213) 排序进入上下文；[controller.py:370–390](../src/component_method/workspace/codemeepo/controller.py#L370-L390) 注入不证明采用。经验从 [experience.py:68–154](../src/component_method/workspace/codemeepo/experience.py#L68-L154) 审核发布到 [workspace.py:37–42](../src/component_method/workspace/codemeepo/workspace.py#L37-L42) 指定版本，非自动全局学习。未见本提交下可关联 run、模型请求、工具结果和交付物的完整归档；不能推断外部从未运行。

## Mock 与真实执行矩阵

现场首轮不设 PILOT_TEST_IMAGE：40 通过、8 跳过。第二轮用已有本地 `sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14`，原样执行 `PILOT_TEST_IMAGE=<上述完整ID> PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider -o addopts='' -q -rs --tb=short tests/migration/test_codemeepo*.py`，输出 `48 passed in 25.48s`。另执行 `node --test --test-name-pattern=CodeMeepo dsh/plugins/component-method-console/test/{terminal,workspace}.test.mjs`，2 通过，0 跳过。非全仓回归。下表为分册静态测试矩阵的实跑补充；同一用例可同时有真实进程和假模型。

|用例位置|真实执行|替身及不能证明的部分|
|---|---|---|
|[控制:53–146](../tests/migration/test_codemeepo.py#L53-L146)、[隔离:13–72](../tests/migration/test_codemeepo_isolation.py#L13-L72)|状态转移、中断、Docker Oracle、挂载检查|脚本翻译、部分假校验、假 Backend，非真实 Agent 隔离全链|
|[Oracle:30–161](../tests/migration/test_codemeepo_oracle.py#L30-L161)|冻结、真实探针、审批到交付和离线回放|部分 observe、ask、翻译被替换；不证明模型测试设计|
|[规划:32–157](../tests/migration/test_codemeepo_planning.py#L32-L157)、[骨架:13–95](../tests/migration/test_codemeepo_skeleton.py#L13-L95)|真实 AST、顺序、桩检测、容器检查和只读源|脚本翻译、预写容器命令，非自主规划|
|[知识:94–318](../tests/migration/test_codemeepo_knowledge.py#L94-L318)|版本、失效、冲突、排序、命中、含真实容器门禁|手造卡片、假翻译、预设范例及诊断；无模型采纳证据|
|[工作区:67–298](../tests/migration/test_codemeepo_workspace.py#L67-L298)|CLI、快照、恢复、发布、复验、共享规则，含真实 Docker 分支|翻译替换，语义预设，多数门禁替换；不能外推项目 B 行为收益|
|[终端:110–125](../dsh/plugins/component-method-console/test/terminal.test.mjs#L110-L125)、[Web:224–255](../dsh/plugins/component-method-console/test/workspace.test.mjs#L224-L255)|状态隔离、参数和配置名转发|临时数据、模拟模型或命令，未跑真实迁移|

### 外围复测：有一项失败，不合并为全绿

取消 COMPONENT_DSH_REAL_INTEGRATION、OPENAI_API_KEY、DEEPSEEK_API_KEY，运行 pytest 的 `tests/agent_runtime/test_dsh_{backend,events,profiles,real_integration}.py`、`tests/stage_04_component_build/test_extraction_admission.py`、`tests/stage_05_library_publish`、`tests/stage_06_retrieval`。输出 `1 failed, 111 passed, 2 skipped in 0.98s`。两项 [DSH 集成:14–16、144、248](../tests/agent_runtime/test_dsh_real_integration.py#L14-L16) 未启用；其本地 HTTP 响应也不是真模型。

[检索测试:484](../tests/stage_06_retrieval/test_component_retrieval.py#L484) `test_dsh_retrieval_uses_masked_container_and_validated_checker`：`AssertionError: assert '/tmp/pytest-...sked0/library' == '/component-library'`。[分派:283–284](../src/component_method/retrieval/service.py#L283-L284) 本次进入 [host:526–532、586](../src/component_method/retrieval/service.py#L526-L532)，非 [Docker:329–332、386](../src/component_method/retrieval/service.py#L329-L332)。单独指定 `COMPONENT_DSH_STAGE_RUNTIME=docker` 重跑同一测试 `1 passed in 0.04s`，不覆盖首次失败。[选择规则:80–95](../src/component_method/agent_runtime/stage_plane.py#L80-L95) 允许环境分流；测试 404–447 使用假容器和假 Backend，不能证明真实隔离。P0 建议明确两种执行平面各自的验收契约，要求屏蔽时不可将 host 视作等价。此为独立检索链，不是 CodeMeepo 在线 Top-K 测试失败。

**版本断点：** [库分册第 30 行](audit-library.md#L30) 的历史方法发布为 methodology-1，CodeMeepo 卡片读取仅认 schema 7/8；不能把该历史方法库与显式审核的经验规则版本混为一谈。应直接拿真实发布物验证，不用自制 schema 8 替代。

**完整性限制：** CodeMeepo 包内十个源码文件及七个专项 Python 测试文件按分工通读。DSH 第三方外围和部分抽取、检索、发布实现及外围测试只按调用点核读，具体见 [DSH 范围](audit-dsh.md#L45) 和 [库范围](audit-library.md#L55)。因此本版是有边界的审计报告，不宣称已满足所有外围文件逐行全读；未覆盖处不作不存在的推断。

## 真实模型端到端验收方案（尚未执行）

1. 另获授权后，仅用允许发送的独立项目 A/B；冻结原版、目标工具链、镜像、角色模型版本、预算、输入配置、库版本和测试摘要。保留原版外部 O 与未用于修复的盲测 H。验证端隔离；禁止把隐藏断言、密钥或原始私有日志写入提示。未配置成功记 blocked，不改用替身。
2. A 至少含依赖环、同名符号、跨模块状态、错误路径、公共 CLI、副作用和一个 O 未覆盖行为。分别运行可信测试提取与仅规格草拟两路；源端重复、错误目标负对照、人工签署后冻结。缺审批、零发现、异常跳过、错误映射或隐藏输入可见均不得成功。单独记录现状不支持的步骤，禁止人工代做后算通过。
3. 默认配置与显式语义/骨架配置分别运行。逐角色以 run、里程碑、attempt、请求 ID 串起脱敏输入范围、响应摘要、工具名/参数摘要、真实结果、下一轮选择、目标 diff 与报告。L3 必须看到模型选工具并消费返回；L4 还须看到自主计划、失败、修正、独立复验。固定顺序的多个请求不能升级。未自然出现修复则标未覆盖，另用预先冻结的故障项目，不修改被审系统。
4. 按[计划:145](codemeepo_migration_plan.md#L145) 重现 A/B → B/C 回归 → D → 回补，逐 ID 核对旧门禁保留、只延期应延期项、一次回补、预算封顶。用同签名错误常量、遗漏异常、跨文件错误调用及状态丢失检查全绿后仍拒收；记录缺口和新里程碑，再审最终摘要。中断验证、回补、发布并恢复，查预算和案例幂等。
5. 对项目 B 保持模型、输入、预算一致，空库、仅普通参考、普通参考加热缓存、再加 A 已审核经验四组各独立重复至少三次。加入不适用版本反例。逐次核对来源 ID → 提示 → 特有目标实现 → 独立行为测试，盲审排除原项目已有写法；仅命中不得计为复用。失败、回滚、证据过期和未审批项不得传播。
6. 在全新环境对冻结交付副本独立执行构建、单测、全量 O、H 和逐符号 C3 复核；比较预期与实际执行 ID、失败/跳过、未决义务、最终摘要及案例数。全部通过且无未决项才验收该样本。保留独立评分与内部判定差异；任何误放行阻断，不把单个成功样本外推为通用迁移能力。

## 建议补齐顺序（待审核，不是开发授权）

|优先级|依据和动作|退出条件|
|---|---|---|
|P0 验收可信度|准备表 23、控制表 21–32：统一审批和来源要求，核实单测发现与执行，分离基础设施错误，核清延期粒度，约束最终交付证据|负对照均拒收；每个成功摘要均能独立重判 C1/C2/C3|
|P0 真实证据|按上述方案先对原版留基线，再另审修订；记录角色、模型、工具及只读边界|不靠替身还原一次完整迁移、一次失败修复及一次阻断|
|P1 全仓分析与规划|准备表 18–30：让角色按需查看依赖、测试和构建事实；允许 Planner 提交可校验分组和缺口重规划，控制器保留否决权|变更一条关键依赖实际改变计划，非法安排被拒；范例在隔离环境可执行|
|P1 实质覆盖|准备表 31–33：联合调用者、被调者及外部契约复核；不确定项转审|未测行为和跨文件反例不放行，补后重新绑定摘要|
|P2 经验演化|知识分册及 knowledge.py:216–294：保留严格规则通道，复杂轨迹单独审查适用前提、版本、反例和撤销|双项目对照能证明采用与正确性，错误经验不可再命中|

本报告仅供本地审核。没有发布、提交、补写实现或用新代码证明现有能力。
