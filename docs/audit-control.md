# 控制链审计：从迁移入口到离线复验

基线 `branch2` 的 `e648d09a7878204f646ca76cb570b9b22282a277`，按该 Git 对象读取，不采用隔离工作树默认 HEAD。对照原图 Phase 1B、Phase 2 非性能路径及其前置接线。**未运行程序或测试，未调用模型。** 以下每行的真实模型运行证据均为“无法确认”：所列测试不是此类证据；“已实现但未经真实验证”仅评价限定范围内的静态执行路径。以下不推断工作区外历史运行。

## 入口与行号索引

行号按下列文件简写；各节点链从 E 开始，除复验从 V 开始。箭头表示控制流，含返回后的调用，不表示进程间调用。

- F = [workflow/workspace_migration.py](../src/component_method/workflow/workspace_migration.py#L81)，M = [workspace/migration.py](../src/component_method/workspace/migration.py#L50)，B = [workspace/corpus.py](../src/component_method/workspace/corpus.py#L83)，X = [validation/execution.py](../src/component_method/component_build/validation/execution.py#L12)。
- W = [workspace.py](../src/component_method/workspace/codemeepo/workspace.py#L21)，C = [controller.py](../src/component_method/workspace/codemeepo/controller.py#L111)，K = [checks.py](../src/component_method/workspace/codemeepo/checks.py#L13)，R = [review.py](../src/component_method/workspace/codemeepo/review.py#L10)，P = [planning.py](../src/component_method/workspace/codemeepo/planning.py#L223)。
- **E**：`python -m component_method.workflow.workspace_migration --workspace … --scenario … --project … --mode codemeepo --config-ref …` → F81–119 `main` → M171–179 `execute` → W62–145 `execute` → W21–55 `_profile`，M125–145 `_snapshot` → C116–159 `run_auto → _run` → `inventory → prepare`，可选 `prepare_knowledge → review.design` → C159–221 `_check_inputs`、生成/恢复状态 → C222–251 循环。记循环内 `_advance` C332 起为 **A**。CLI 默认 `auto` 走 M195–262 的 `batch/direct`，不会自动选择 CodeMeepo；**所有 E 行均非全局默认**。API [__init__.py:3–5](../src/component_method/workspace/codemeepo/__init__.py#L3) 另导出 `run_pilot`，C111–118、134、243 表明固定计划不做自动规划/Parity，也不经 W 交付。
- **T**：A → C352–390 新建或复制候选，按条件 `knowledge.retrieve` → C84–108 `_translate` → M50–82、88–108 `_agent → DshHeadlessBackend.validate_runtime → Docker → invoke → backend.run(AgentRunRequest)` → C391–407 `digest` 比写集并保存候选。DSH 内部详见内核审计。**G**：A → C408–417 → K59–81 `validate → observe` K13–28 → M25–33 `_copy` → X12–57 `execute_invocation → docker.containers.run → wait/logs` → K50–81 宿主比较和诊断 → C413–472 更新历史及下一状态。
- **V**：F103–115 `--task … --validate-run …`（不附 `--mode codemeepo` 或 `--config-ref`）→ M297–304 读已有报告分流 → W209–289 `revalidate → _profile(for_validation=True) → _copy → validate`（同 G 的 K、X 段）`→ audit` P309–344 → 写复验及案例状态。

## 逐节点追踪

每行能力四列合并为 **模型 / 工具 / 自主权 / 多轮反馈**；“固定”表示程序执行指定操作，不是模型自行选工具；“外环”指控制器调度，不能给被调的角色升级。启用列是进入 E 后的默认和主链接线。测试号查下表。状态“已实现”均指已实现但未经真实验证。

|原图需求|入口及实际链（含行号）|等级、状态；能力四项|启用/主链；规则、缺失|测试|建议 → 验收|
|---|---|---|---|---|---|
|源仓、审批锁、独立 Oracle 输入|E → W21–55、110–132 → C21–77|L1 部分实现；无/固定文件/无/无|必经；只有含 `source_digest` 的配置校验审批摘要和写位；源摘要比较还要求值为真。无该键的普通配置也能运行，并非强制冻结。镜像、命令形态与用例 ID 检查不证明测试强度。|W1、O|正式交付要求有效审批与源绑定，区分试验配置 → 缺审批、源漂移、可写配置均不得正式交付。|
|状态机、预算与断点|E → C121–133、159–251、400–417 → A|L1 已实现；无/固定锁与文件/无/外环|必经；显式续跑，校验输入摘要和检查点。总预算可选，按已记入 history 的验证轮次计，不是模型请求数；验证异常可复用候选。|C1、W2、W5|分开记录调用与判定次数 → 在翻译、验证、交付各中断一次，核对重入、重复调用及摘要变更拒绝。|
|按计划、参考及经验翻译|E → T → G|L3 路径已实现；DSH 模型路径/受控 shell/可选命令及改写/工具轮次与外环|常规轮启用；首次骨架 M0、首次 final、已有 candidate 不重新翻译。`library=None`，仅传筛选建议，非直接挂载全库。骨架才另挂 `/original:ro`。写集为事后文件摘要检查，不是逐命令隔离；无强制采纳依据。|I、D、N|保留运行 ID、脱敏工具轨迹和源码差异 → 真实读原件、编辑、复测，核对建议与具体实现对应，越界候选不得验收。|
|只读 Validator 与累积 Gk|E → A C336–350 → G|L1 部分实现；无/固定 Docker/无/外环|必经；按引入次序去重，排除未重新引入的 deferred。骨架 normal 用 incremental_unit。build/unit 仅看退出码；Oracle 对比退出码及 stdout/stderr。不是自主评估 Agent。|C1、D、I、O|独立验证测试发现数、覆盖与输出完整性 → 空测试、错误输出、错误退出、超长输出、超时、跨用例写入均应被识别或隔离。|
|失败后修复、耗尽裁决|E → G → C440–455 → C222–245 → T（C362–363、84–97）→ G|L1 调度 + L3 写手，组合有闭环但无自主规划证据；经 T/经 T/修法可选、轮次不可选/有|默认 3 次含首次；传门禁报告，新一轮从上次失败副本继续。K31–56 固定诊断标签，不传实际期望；DSH 异常 M81–82 不走普通失败报告。|C1、D、N|区分基础设施与行为失败并记录修复假设 → 真实模型读诊断产生针对性 diff，全门禁再过；工具异常不可伪装成功。|
|跳过、延期与回捞|E → G → C449–472 → A C336–350 → T → G|L1 已实现；调度无/固定/无/有|默认 `skip_on_give_up=True`，M0、final、parity 不可跳过。回滚后延期的是门禁减历史通过项，不仅是单次失败项。按 skipped 是否非空进入一次合并 retry 阶段，非按剩余 deferred 动态挑选；retry 耗尽仍进 final。|C1|记录回捞原因与剩余义务 → 先失败再被后续覆盖、始终失败两组，核对旧门禁不丢失、未清零不交付。|
|终验与回归修复|E → C468–472 → A C346–359 → G → C433–455 → 必要时 T → G|L1 + L3 部分实现；修复经 T/固定验收及写手工具/只选修法/有|必经；全量 cases，首次不改写，默认再修 2 次，可写全部步骤路径。只判摘要变化，不证明业务有效变化。**先 final 再 Parity**，非图示先 Parity 后最终回归；补丁通过也再进 final。|C1、D、W2|标明流程偏差及全量 unit 的有效性 → 仅最终单测发现回归，核对首次无改动、预算与重新审计，耗尽拒交。|
|逐组件结构对齐|E → C243–245、288–291 → P309–344 `audit → inventory` → C299–306|L1 简化替代；无/固定 AST/无/外环|自动模式必经；按源 ID 正向检查解析、存在、空桩、类型、签名、装饰器，不检查多余目标符号，不对比行为或调用链。|P1|增加反向映射和跨模块契约证据 → 添加意外导出、同签名错误实现、调用方不兼容三组反例分项识别。|
|语义与跨模块一致性|E → C146–155、292–298 → R84–115 `semantic → ask` R10–28 `DeepSeekClient.chat` → C299–306|L2 部分实现；有模型代码/无/逐 ID 判别/每文件独立请求，外环复审|`semantic_review` 默认关；仅 matched 行按单文件提供前后全文、brief、ID。缺 ID 报错，partial/uncertain 作为缺口；未输入其他模块正文、运行轨迹或调用图。**联合跨模块模型判定在此链未实现**。|W3、O|加入调用方、被调方和差分观测 → 单文件看似合理但组合语义错误的变更必须定位到关联 ID；保留真实请求摘要与判定理由。|
|缺口回填及预算|E → C299–329 → A C349–351 → T → G → C471–472 → final → C243–245|L1 调度 + L3 写手，部分实现；经 T/经 T/只选修法/有|有缺口触发；P297–305 默认 2 轮，耗尽失败。固定合并成 Pn，写路径为缺口文件，全量测试；无重新划分范围的 Planner 决策。|P1、W3|允许经审查的跨模块补丁方案 → 超出缺口文件的必要修改有可审查处置，持续缺口达预算不发布。|
|交付目标、报告和案例|E → C250–284 → W146–206 → B83–103 `record_case` → F120–124|L1 已实现；无/固定文件/无/可续跑|自动交付需变化、完整 Parity、摘要相符、无延期。先改名发布再登记案例，登记异常可已有结果目录；CodeMeepo 明确跳过一般 `enqueue`，登记不等于经验归档。|W1、W2、W4|显式区分已复制、已登记与可消费 → 登记中断后不得被消费者误视作已完成，续跑只登记一次，校验前后摘要。|
|离线复验|V → W226–258、259–289|L1 已实现；无/固定 Docker/无/可重复|需主动发起；重跑全验证与结构判定，语义开启时核验旧证据而不重新推理。|W1–W3、O|分别披露冻结语义结论和当次实测 → 不配模型复验可行，结果、配置、语义证据变更均拒绝。|
|基准与优化|C222–251、433–472 未见对应阶段|按要求暂缓；不评级|不计缺失|不要求|不纳入验收。|

### 验收可信边界与文件消费

- K13–28 与 X25–42：每条命令单独临时副本，候选挂 `/repository:ro`，`/work:rw`，无网络；“只读”指候选与外部裁决，不是命令完全不可写。build 产物不自动流入下一条命令。X41、50–52 仅保留各流末 1 MiB 并替换解码错误，K74–80 比较的是处理后文本，不可声称任意二进制或长输出精确等价。K26–27 超时抛出，不作不通过的模型反馈。
- W118–132 `oracle_manifest.json`；C135–141、188–216 `raw_inventory.json`、`skeleton.json`、`common_refs.json`、`call_graph.json`、`milestones.json`、`analysis.md`：在此主链只见写文件，实际消费的是内存 `cases/raw/scope/plan/context` 和快照；R37–81 分析文本传给规划建议，不是重新读取 Markdown。C379–390 `retrieval.json` 对应的 `hits` 在内存注入，文件存在不能证明模型采纳。C318–329、349–350 执行 `state.patches`，不是读版本计划文件。M78–82 写 `agent-summary.json`，当前控制器不以总结判通过。
- C150–151 语义续跑读 `plan.json`，C165–168 读 `state.json`；W146–179 读取报告、Parity 和范围，W229–245 复验读取冻结证据。不能笼统称所有产物都不消费。

## 测试与替身矩阵（只审查测试代码）

|编号及证据|保留的真实逻辑|替身或局限|
|---|---|---|
|C1 [test_codemeepo.py:9–125](../tests/migration/test_codemeepo.py#L9)|状态、回滚、续跑、越界、旧门禁|脚本写注释，模拟判定、超时及失败；固定计划不含自动审计。|
|D [同文件:128–146](../tests/migration/test_codemeepo.py#L128)、[test_codemeepo_workspace.py:162–182](../tests/migration/test_codemeepo_workspace.py#L162)|条件 Docker、实际 K 验证与部分复验|均脚本翻译；工作区另将 smoke 换为 import sys。|
|I [test_codemeepo_isolation.py:13–72](../tests/migration/test_codemeepo_isolation.py#L13)、[test_codemeepo_skeleton.py:32–95](../tests/migration/test_codemeepo_skeleton.py#L32)|条件容器与挂载边界|替代 DshHeadlessBackend，不能证明模型工具选择。|
|W1 [工作区:13–98、129–146](../tests/migration/test_codemeepo_workspace.py#L13)|CLI、配置约束、输出与复验路径|普通配置无 source_digest；44–53 同时替换翻译、控制器验证和复验，不能证明测试通过。|
|W2 [工作区:101–126、149–159](../tests/migration/test_codemeepo_workspace.py#L101)|中断恢复、失败不发布及复验状态|W1 替身，加模拟登记异常或失败判定。|
|W3 [工作区:185–246](../tests/migration/test_codemeepo_workspace.py#L185)|补丁、缺失判定、冻结证据校验|W1 加替代 ask，按 print 文本预设结论；没有真实语义裁决。|
|W4 [工作区:249–284](../tests/migration/test_codemeepo_workspace.py#L249)|审核令牌、发布和第二次检索命中|W1 加固定文本替换，同一项目改配置，不证明跨项目模型采用。|
|W5 [工作区:287–298](../tests/migration/test_codemeepo_workspace.py#L287)|总预算与公开报告|W1 替身。|
|P1 [test_codemeepo_planning.py:72–148](../tests/migration/test_codemeepo_planning.py#L72)|结构与回填、条件 Docker|99–100 假写手与全绿门禁，143 脚本翻译。|
|N [test_codemeepo_knowledge.py:176–188、289–318](../tests/migration/test_codemeepo_knowledge.py#L176)|参考进入请求、诊断排序|183 替代 `_agent`，296 替代 `observe`。|
|O [test_codemeepo_oracle.py:110–161](../tests/migration/test_codemeepo_oracle.py#L110)|条件 Docker，冻结→骨架→交付→离线复验→经验预览|128–146 固定模型回答与源码替换；非真实模型 E2E。|

条件 Docker 用例需 `PILOT_TEST_IMAGE`，未据此断定该环境具备镜像或测试已运行。优先验收：先证明审批和判定边界，再记录同次运行真实工具、失败与修复，最后以跨模块反例和另一个项目验证语义及复用。所有建议均未实施。
