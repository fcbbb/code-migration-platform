# 准备、规划与对齐：需求追踪附表

对象 e648d09（按指定提交直接读取，非隔离目录 HEAD）。基准为原图 0A–C、1A、1B 审计分支及 [实施计划](codemeepo_migration_plan.md) 13–18、82–107、147–157、173、189–196 行。本表只报告静态证据与测试设计；未运行项目、未调模型。**所有节点的真实模型运行证据均无法确认；没有任何节点据此认定真实验收通过。** L 表示代码路径能力上限。性能按要求暂缓。

## 调用链与字段约定

路径相对 [src/component_method/workspace/codemeepo/](../src/component_method/workspace/codemeepo/)。P=[planning.py](../src/component_method/workspace/codemeepo/planning.py)，O=[oracle.py](../src/component_method/workspace/codemeepo/oracle.py)，K=[knowledge.py](../src/component_method/workspace/codemeepo/knowledge.py)，S=[skeleton.py](../src/component_method/workspace/codemeepo/skeleton.py)，R=[review.py](../src/component_method/workspace/codemeepo/review.py)，C=[controller.py](../src/component_method/workspace/codemeepo/controller.py)，W=[workspace.py](../src/component_method/workspace/codemeepo/workspace.py)。数字为行号。各行按以下公共链前后缀拼接；“默认”指显式选择 CodeMeepo 后。

- **草拟**：O309–333 main --spec → O228–246 build → migration._snapshot → P142–164 inventory。独立 CLI，非迁移自动步骤；O278–291 prepare、_check_inputs、符号校验 → O319–325 工作区外写草稿。**冻结**：第二次 main --approve --ref → O294–306 freeze → _exclusive → W21–55 _profile → W116–145 比对与运行。
- **主**：[migration.py:171–177](../src/component_method/workspace/migration.py#L171-L177) execute(mode=codemeepo) → W62–145 execute、_profile、写公开 manifest → C116–159 run_auto → _run(automatic=True) → inventory → prepare → 可选 prepare_knowledge、review.design → _check_inputs → C186–250 初始快照、持久化、_advance、_review。C111–113 run_pilot 是另一入口。
- **模**：R10–28 ask → [llm_client.py:49–80](../src/component_method/component_build/context/llm_client.py#L49-L80) DeepSeekClient.chat → POST /chat/completions → urlopen → JSON。具备真实 HTTP 请求路径，未提供仓库、shell 或工具协议；每次仅 system 和当前输入，非连续对话。**注入**：C369–390 retrieve → 保存 retrieval.json → advisory → C84–108 _translate → reference_data_only → migration._agent。**审计**：C242–245 _advance 返回 unchanged 或 verified_candidate → C288–301 _review → P309–344 audit → 可选 R84–115 semantic → parity-N.json、parity.json → C302–329 预算判定与追加 → C332–390 再执行；W154–176 发布前检查，W238–253 离线复验使用冻结证据，不再次调模型。
- 所有 L1 行均为**无模型、无自主工具、无自主决策、无角色多轮反馈**，即使代码调用 AST、Docker 或循环。L2 行均走“模”，**无自主工具、无自主多轮**，具体决策权见各行；外层重试另述。测试编号在下表展开。

## 节点矩阵

|节点及原始要求|入口 → 执行与证据|默认 / 主链接入；等级、决策和状态|简化、缺失 → 补齐方案；验收方法|测试|
|---|---|---|---|---|
|0A 全量清单、符号和依赖|草拟及主 → P142–164 digest、ast.parse → P30–62 _symbols、65–76 _imports、78–139 _Calls/_resolve_calls → C135–139、198–200|主默认；L1 **部分实现**|仅解析 .py，符号递归止于函数，键是路径与限定名，签名单列，重复定义报错；词法边不等于动态分派。补未决依赖审查；用嵌套、动态、别名、同名、坏文件逐项对人工清单。|T1|
|0A Scoper 按项目事实提出有理由剔除|草拟 → O241–246 → O135–151 _propose_scope → 模 → 合入 exclude → 冻结 → 主 P199–222|suggest_scope 必须为 true，主不重调；L2 有提议权无独立审批权，**部分实现**|只收 brief 和路径，不收实现、依赖或入口证据；检查路径、非空理由，不核实授权。补证据定位及关键入口独立审批；同名不同职责模块盲测，越权排除应拒绝。|T2|
|0A Σ 冻结与机械兜底|主 → P199–241 prepare → C158、198 → P309–344|默认；L1 **部分实现**|未排除解析错误、空范围或非启动 covers 不覆盖模块则拒绝；非 Python 仅列名，覆盖按模块而非符号。补未覆盖符号及理由表；同模块两个函数只测一个须显示另一项未覆盖。|T1、T2|
|0B 可信源测试抽取与 Golden I/O|草拟 → O241–254 build/unit → O267–277 probes → O33–120 _samples/_vectors → O123–132 _golden → checks.observe 两次；O20–30 DRIVER|无 contract 时 discover 默认开，非主自动构建；L1 **简化替代**|不判断套件可信度；只抓 from 导入的直接字面量调用，另配四种原始类型固定向量，公开顶层同步函数、最多100探针。记录结果/异常、参数及输出，不是完整副作用轨迹。补场景适配与归一化；验收参数化、异步、落盘与波动样本。|T2、T3|
|0B 无可信测试时独立设计契约|草拟 → O249–259 → O154–225 _author → 模 → 固定 DRIVER → O278–291|有 contract 才调用，不自动按可信度分流；L2 能选输入和预期，**部分实现**|只送规格与公开同步函数签名，不读目标，限制1–100例，禁自选命令。无测试仍需 unit；不强制三类样例、规格冲突裁决或错误目标检出。补反例验证和冲突审批；要求覆盖正常、边界、异常并检出预置错误实现。|T2|
|0B 审核锁定与清单|冻结 → W21–34、116–132 → 主；用例本体传 C139、159|批准路径可用；L1 **部分实现**|独占写入、0400、摘要校验；W30 只有存在 source_digest 才校验审批与写位，W116 仅真值比源摘要。摘要一致不证明独立审批人。补强制审批来源与快照绑定；缺摘要、空摘要、改权限、换源、同名重写均应阻断。|T2、T3|
|0C 普通库版本与可追溯性|主 → W43–54 → C140–144 → K74–120 prepare_knowledge → K15–37 _library、40–51 _card|仅配置 general_library 读取，不自动抽取发布；L1 **部分实现**|固定工作区版本路径、schema 7/8、Python、已知未审核标志过滤；K34 缺文件摘要时回退实算值。补正向审核凭证与来源核验；缺审核、缺摘要、旧签名均不得自动绑定。|T4|
|0 Analyzer 理解架构、依赖及构建|主 → C145–155 → R37–50 design → 模 → R67–73 Planner、C201–215 analysis.md|semantic_review 默认关，续跑复用计划；L2 仅出分析建议，**部分实现**|只见 brief、符号 ID、词法边和 imports；没有完整源码、构建文件或工具，输出限2000字符 R31–34。补按需只读源码、构建证据；对同结构不同业务、隐式依赖项目要求定位具体差异。|T3、T5、T6|
|1A 共性参考映射至 Σ 与计划|主 → K54–71 _anchors → K100–133 → C156–157、195–199 → 注入|配置有匹配库才有参考；L1 **部分实现**|按 file_id、unit_id、种类匹配，签名是匹配后从当前 Σ 填入，不校验库签名。common_ref_ids 写入步骤，但 K189–203 检索按写路径，C85–88 不直接传 IDs。补版本、签名与歧义校验，检索按绑定 ID 对账；同名变签名须进入候选。|T4、T5|
|1A Reference Author 生成目标侧可用范例|主 → R51–62 design → 模 → R67–73 与 C156–157 → K189–213 → 注入|semantic_review 且有 references；L2 可提议范例，无执行权，**部分实现**|仅校验 ID 集与短文本；没有编译、导入、契约测试；Top-K 可挤掉参考。补独立沙箱和适用条件；错误 API 和不能导入范例须拒绝，正确范例须有可重放验证及实际补丁证据。|T5|
|1A 依赖规划、Tₖ、严格映射|主 → P167–196 _ordered_groups → P223–306 prepare → C159、200、242、332–390|默认；L1 **简化替代**|本地显式导入拓扑、环压缩、每组一个里程碑、跨文件测试按最晚模块引入，缺独立门禁拒绝。source_id=target_id；不按行为拆组，不以调用图决定顺序。补受约束行为分组；用无导入但有运行依赖、跨组唯一测试的项目审查计划。|T1|
|1A Planner 拥有实质规划权|主 → C139 先定计划 → C148–155 → R63–81 → 模 → step.instructions → C84–108|semantic_review 默认关；L2 只能追加提示，**简化替代**；模型自主改组、改映射与改门禁 **未实现**|返回必须与既有 ID 集相等；代码只拼文本，不采纳新拓扑。补结构化候选与确定性校验；相同依赖不同业务约束应产出可解释的新组及测试顺序，非法映射被拒。|T3、T5、T6|
|1A 目标骨架、签名桩与启动接缝|主 → P285–296 → C188–194 → S27–37 generate → S10–24 _interfaces → C355–368、410|skeleton 默认关，开时要求 incremental_unit；L1 **部分实现**|复制 before，范围内 AST 改写，保留导入、签名、装饰器，函数抛 NotImplementedError，删除普通赋值和注解初值。compile 不保证可导入，未自动生成测试适配器。补跨模块常量/默认参数依赖检查；验证导入、启动、无业务体、源不变及真实翻译从骨架开始。|T3、T7|
|1B Parity 结构对齐与缺口|审计 → P11–27 _stub、309–344 audit → C288–329|自动主链默认；L1 **部分实现**|按同键、类型、签名、装饰器与明显桩判定；同签名返回错误常量可匹配，合法 return None 可判桩。补行为证据与不确定分流；吞异常、错误常量不能凭 matched 通过。|T1、T8|
|1B Parity 实质行为和跨模块一致性|审计 → R84–115 semantic → 每个 matched 所属文件各一次模 → C296–329|semantic_review 默认关；L2 有否决权，**部分实现**；显式联合跨模块语义审查 **未实现**|只见当前文件前后文本、ID 与 brief，检查返回集合、枚举及理由。无依赖文件联合输入或自主查证；uncertain 进入缺口而非专门人工队列。补依赖邻域与行为证据、人工裁决；对调用方与被调方单位冲突的夹具要求指出两端行号并阻断。|T6|
|1B 缺口回填与复核|审计 → C299–329 Pn → C349–390 → 再审计；W238–253 离线核对|默认 parity_budget=2，允许0–20，P297–305；L1 **已实现但未经真实验证**（仅指有界调度）|外部循环传 gaps、限定写路径、引入全部测试；预算耗尽失败，不是审查角色自行修复。补真实运行轨迹；一次修好、耗尽、篡改证据三组均检查快照与发布。|T1、T6|

## 测试覆盖与证据边界

测试位于 [tests/migration/](../tests/migration/)，文件名前缀为 test_codemeepo_。以下是**源码安排与断言**，不是执行结果。PILOT_TEST_IMAGE 条件不满足时相应测试跳过。

|编号|文件与行号|实际覆盖|不能证明|
|---|---|---|---|
|T1|[planning.py](../tests/migration/test_codemeepo_planning.py) 32–80、149–157；83–117；120–146|真实 AST、环、漏测、静态边、桩；回填用假翻译与假验证；镜像分支真实 Oracle 但假翻译|动态完整性、真实语义判断或模型修复|
|T2|[oracle.py](../tests/migration/test_codemeepo_oracle.py) 30–56、66–107|真实文件锁定逻辑，observe 替身；Scoper/Author 的 ask 返回预设排除、平方样例或非法结构|真实范围推理、独立设计与缺陷检出|
|T3|同文件 59–63、110–161|镜像条件下真实探针及交付复验流程；后者 128–146 替换 ask、_translate|完整真实模型端到端|
|T4|[knowledge.py](../tests/migration/test_codemeepo_knowledge.py) 13–132、135–186、189–217、220–258、289–318|手造审计库，普通夹具替换 validate；真实匹配、热规则、冲突、排序、漂移逻辑；镜像分支恢复真实验证但假翻译|真实发布库生成质量、参考导致实现改善|
|T5|同文件 261–286|预设 modern(x)，替换 ask、_translate，校验 retrieval.json 与续跑|可执行范例、模型采用、规划决策|
|T6|[workspace.py](../tests/migration/test_codemeepo_workspace.py) 185–246|预设角色返回，字符串判断 partial；验证回补、证据损坏与缺判恢复|真实语义推理、跨模块否决|
|T7|[skeleton.py](../tests/migration/test_codemeepo_skeleton.py) 13–29、32–95|真实单文件 AST；镜像分支以假 DshHeadlessBackend 执行预写命令查挂载|真实 Agent 翻译、复杂跨模块启动|
|T8|[knowledge.py](../tests/migration/test_codemeepo_knowledge.py) 154–165|假翻译写 pass，检查对齐失败不导出|真实错误语义检测|

## 产物消费与验收顺序

C135–159、195–215、369–390 和 W118–145：raw_inventory、call_graph、analysis、common_refs、milestones、oracle_manifest、retrieval 的**文件**在正向链上主要是投影；数据通过内存对象进入后续步骤，不能一概称作死功能。analysis 的 notes 传 Planner，pattern 可传 Translator；反之仅看 common_ref_ids 或检索命中不能证明采纳。C150–151 的 plan.json 与 W238–246 的 parity.json 有显式回读。

1. **P0**：先核实 Oracle 审批路径、未覆盖符号、错误目标检出及结构匹配误判；保存批准摘要、源快照、实际执行 ID、目标摘要及逐符号结论。无批准或关键缺口不得交付。
2. **P1**：对授权小型多模块项目分别运行默认、开启语义、开启语义与库三组，固定模型和用例；单独启用草拟阶段 suggest_scope 与 contract。保存脱敏请求 ID、模型版本、输入摘要、结构化返回、计划变化、补丁与门禁结果，不用桩替换任何角色。
3. **P2**：覆盖动态入口、跨模块副作用、可执行参考与错误范例、骨架常量依赖。比对有无参考的实现差异与独立终验；只有确实进入上下文、可定位到目标改动且通过验收，才记为采用证据。
