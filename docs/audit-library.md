# 组件与经验：追踪矩阵及测试证据

依据 e648d09 提交对象，原图 0C、1A 左、1B-D、2 回流及[计划 100–104](codemeepo_migration_plan.md#L100)、[155–157](codemeepo_migration_plan.md#L155)、[183–195](codemeepo_migration_plan.md#L183)。组件融合是项目扩展，不能借用论文实验作为运行证据。未运行项目或模型；**各行真实模型运行证据均为无法确认**。等级为代码路径上限，不是验收结果。四位依次指模型调用路径、自主工具、自主决策、多轮反馈；“外”指控制器重复执行，固定文件操作不计自主工具。测试编号见后表。

## 共用链路及行号索引

- S = [X：workflow/workspace_extract.py:196–206](../src/component_method/workflow/workspace_extract.py#L196) → run:170–193。独立 CLI，不由迁移隐式启动。B 为 [component_build/pipeline.py](../src/component_method/component_build/pipeline.py)，A 为 [library_publish/artifacts.py](../src/component_method/library_publish/artifacts.py)。
- M = [workflow/workspace_migration.py:95–122](../src/component_method/workflow/workspace_migration.py#L95) 显式选 codemeepo（默认 auto）→ [workspace/migration.py:173–177](../src/component_method/workspace/migration.py#L173) 提前返回 → [W：workspace/codemeepo/workspace.py:62–70,139–145](../src/component_method/workspace/codemeepo/workspace.py#L62) execute → _profile → [C：controller.py:116–157](../src/component_method/workspace/codemeepo/controller.py#L116) run_auto → _run。不会进入普通模式 [migration.py:245](../src/component_method/workspace/migration.py#L245) → [corpus.knowledge:37–80](../src/component_method/workspace/corpus.py#L37) 当前库、共享库、最多三个案例回退。
- K = [knowledge.py](../src/component_method/workspace/codemeepo/knowledge.py)，E = [experience.py](../src/component_method/workspace/codemeepo/experience.py)，R = [review.py](../src/component_method/workspace/codemeepo/review.py)。M 仅在配置存在 knowledge 键时构造 context，空对象也启用热学习（C:140–144,195–197；K:74–133）。
- T = M → C:242 _advance → [C:369–390](../src/component_method/workspace/codemeepo/controller.py#L369) K.retrieve → 内存 hits → 首个 step.advisory → [C:84–108](../src/component_method/workspace/codemeepo/controller.py#L84) _translate → 命中时 prompt.reference_data_only → migration._agent(folder, **None**, spec)。没有把组件库目录作为第二参数交给 Translator。首次 final 和骨架首次 M0 跳过编辑（C:355–360）。
- G = M → C:242 → C:412–431 validate → 仅通过时计算已执行新用例声明的 covers → K.learn → C:243–249 _review / _save / K.project。反馈来自 C:446–448。P = [E:145–167](../src/component_method/workspace/codemeepo/experience.py#L145) 独立命令 → publish，不是 G 的自动后继。

## 节点矩阵

|节点与原要求|入口→实际调用、限制及行号|模型/工具/自主/反馈；等级、状态|默认和主链；测试|缺失 → 建议 → 验收|
|---|---|---|---|---|
|0C-1 准备、发现共性|S → X:59–107 source_files、哈希缓存 → X:110–124 extract_units → GraphBackend → clone/AST 信号（频次参数 32）→ recall_candidates → pack_protocol_candidates|否/否/否/否；L1 已实现但未经真实验证|独立扫描默认；M 不调；A1|仅扫描选中语言文件 → 保留漏检清单 → 已知重复/非重复样本核对召回、缓存失效|
|0C-2 抽取并审核|S → X:127–161 prepare_runtime、ComponentAgentRunner → B:18–58 request → [extraction/service.py:160–192](../src/component_method/component_build/extraction/service.py#L160) → [runner.py:476–504,618–638,846–865](../src/component_method/component_build/extraction/runner.py#L476) 容器或主机 backend.run → service:36–157 草稿校验 → B:55–81 validate_artifact_component；同一 runner 默认兼审核，max_repairs=0|有/后端可/后端可/后端内；DSH 路径 L3 已实现但未经真实验证|S 有包且非仅扫描；M 不调；A1|checked_files 是声明，工作区未开外层修复 → 关联工具读取和审核记录 → 真实抽取、拒绝错误草稿、独立运行入口|
|0C-3 发布 full_library 与来源|S → B:95–105 → A:69–92 → A:23–66 核验 validated、摘要、后端、审查，物化组件、audit、schema 8 → X:162–188 → [libraries.py:21–41](../src/component_method/workspace/libraries.py#L21) 复制版本、切 current|否/否/否/否；L1 已实现但未经真实验证|S 有成功且无 validation_failures 才激活；M 须另配；A1|部分失败可产目录但不激活 → 分记状态 → 混合成败核对指针与目录|
|1A-1 普通库源锚定|M → W:36–54 固定路径 → K:15–71,88–125 manifest 7/8、audit、Python、file_id+unit_id+类型 → 从当前 scope 填签名 → common_ref_ids|否/否/否/否；L1 部分实现|需 general_library；接 M；K1、K2|未比库 source_commit、成员源码摘要或原签名；缺 file_sha256 时默认实算值，负面状态过滤非正向认证 → 绑定版本签名及审核证明 → 同名异签名或缺摘要须拒绑|
|1A-2 目标范例和约束|M → C:145–157 → R:37–81 design → R:10–34 ask → client.chat → 每 ID 非空 ≤2000 字符 → Planner 收 patterns，C:156–157 回填 context → T|有/否/仅内容/否；L2 部分实现|semantic_review 默认关且需 refs；接 M；K3|只检 ID 和文本，未验可执行、反例或依赖版本 → 结构化范例独立运行 → 真实发布物正例和错误签名反例|
|1B-D1 启动检索|T → K:136–213 AST 简单调用名、写路径、词交集；历史卡先经 K:115–120 精确审批；默认 K=3，范围 0–10，单独 M0 跳过|否/否/否/外；L1 简化替代|需 knowledge；接 M；K1、K2|不解析依赖版本、别名和语言对；普通卡按路径而非计划 ID 选，热与审核可同分 → 先过滤适用域 → 同名不同包、冲突、同分和空库对照|
|1B-D2 失败回炉检索|M → C:446–448 → T → K:158–188 诊断一致热卡 -1、审核卡 1，层匹配 0/2；仍需 old 在调用中|否/否/否/外；L1 简化替代|有上下文且重试；接 M；K4|旧调用已替掉时不能仅凭诊断召回 → 去敏故障索引 → 类型错误发生在替换后仍能命中且不泄露断言|
|1B-D3 参考和经验影响目标实现|T；另一路 R:63–80 将提示并入 instructions；C:85–95 不直接传 common_ref_ids；K:40–51 仅摘要、限制、最多四入口，K:199–201 最多八符号|注入否/否/否/外；L1 部分实现；模型采纳无法确认|命中时接 M；K1、K3|有真实参数流但非代码复用证明 → 记录采纳/拒绝和补丁位置 → 固定快照模型做去库/加库/错库对照，独立验行为和补丁|
|1B-D4 Distiller 从差异与轨迹提炼|G → K:216–278 只收 normal 非 M0、执行过测试、非 gap、在 covers 中的改动 .py；调用数相等、唯一 old→new 映射，替换后全 AST 一致；附上一轮 layer/diagnostic 和证据路径|否/否/否/外；L1 简化替代|需 knowledge；接 M；K1、K5|非推理 Agent；缺参数重排、导入联改、跨文件协议、反例及因果轨迹 → 扩充候选并独立验证 → 重命名及复合样本逐项验，失败不得沉淀|
|1B-D5 防污染与失效|G → K:218–227,236–265 文件摘要淘汰、同 old 异 new 冲突移除；C:292–298 语义缺口清除；K:281–296 导出；下轮 T 读 state.hot|否/否/否/外；L1 部分实现|同 G；K5|covers 非调用点执行证明；可能先复用才终审 → 补调用点证据与依赖失效 → 未走改动分支、依赖变化、回滚不得复用|
|2-1 全量通过后收录案例|M → W:156–202 校验并发布副本 → [corpus.py:83–103](../src/component_method/workspace/corpus.py#L83) 复制 before/after、核摘要、存 validation/metadata；W:265–288 更新复验|否/否/否/否；L1 已实现但未经真实验证|通过时自动；接 M，不依赖知识开关；W1|案例不是批准规则；corpus:31–34 verified 只读状态 → 复用再核内容 → 中断、复验失败、快照漂移验收|
|2-2 终验候选审核发布|G → K:287–296 → P → E:68–110 状态、快照、候选、历史及文件哈希 → E:19–38,111–142 规则规整、预览摘要、批准、锁、只读包、回执|否/否/否/否；L1 部分实现|有热规则才产候选；独立批准，默认本地；W2|摘要绑定内容与共享目标，不证明独立人员审过；只发 python-api-v1 → 保存审查身份和撤回索引 → 错摘要、错目标、重复发布及复验失败核验|
|2-3 跨项目复用|P 加 shared → [shared.py:12–18](../src/component_method/workspace/shared.py#L12) → E:41–65；B 项目 M → W:36–42 experience_versions → resolve 检包摘要、场景和 schema → K:128,183–188 → T|否/否/否/外；L1 部分实现|需显式版本，同场景；接 M；W2|未证 B 项目采纳；无包版本约束；E:31–35 同 old/new 后项可覆盖诊断 → 加适用域及冲突管理 → 两工作区异项目、同场景与错场景分别验|
|2-4 复杂历史方法回流|[workspace_migration.py:19–58,120–122](../src/component_method/workflow/workspace_migration.py#L19) maintenance → extract → prepare_history → [methodology/pipeline.py:255–360](../src/component_method/component_build/methodology/pipeline.py#L255) → [publish.py:26,288–305,350–351](../src/component_method/component_build/methodology/publish.py#L288) methodology-1；K:15–32 只收整数 7/8 且需 audit_file|独立流水线有模型路径；M 桥接否/否/否/否，桥接未实现，不虚设等级|M 明确不自动 enqueue；手工生成也格式不兼容；W1、K2|方法库并非 E 的规则包；不可算在线 Distiller → 设计审批适配 → 用真实维护输出输入 B，核验受控转换和版本追踪|
|旁路：独立通用检索|[retrieval/service.py:595–686](../src/component_method/retrieval/service.py#L595) run_retrieval_agent → catalog、manifest → _run_dsh_retrieval → backend.run:377 或主机:521；M 实际走 T|旁路有/后端可/后端可/后端内，DSH 路径 L3；M 未接此服务|非 M 默认或必需；R1|旁路不能提升 K 等级；计划未强制替换规则检索 → 分记检索器身份 → 采集 M 调用栈核对输入卡片|

## Mock 与真实覆盖矩阵

仅审测试安排，不声称运行成功。L0 夹具不代表业务实现等级。

|编号与位置|真实逻辑边界|替身和未覆盖项|
|---|---|---|
|A1 [test_workspace_extract.py:11–98](../tests/languages/test_workspace_extract.py#L11)|临时扫描、缓存、产物及指针|52–63 固定 Agent、fake_executor；未交给 M|
|K1 [test_codemeepo_knowledge.py:13–119,176–186](../tests/migration/test_codemeepo_knowledge.py#L94)|绑定、热命中、续跑、提示体|手写库，73–91 通过桩、固定替换，183 替换 _agent；替换不读建议|
|K2 [同文件:122–132,168–173](../tests/migration/test_codemeepo_knowledge.py#L122)|审批、Top-K、摘要不符|13–38 自制 schema 8，不是 methodology-1|
|K3 [同文件:261–286](../tests/migration/test_codemeepo_knowledge.py#L261)|范例进入检索、冻结续跑|ask 和翻译均替换，modern(x) 为预设|
|K4 [同文件:289–318](../tests/migration/test_codemeepo_knowledge.py#L289)|诊断去敏和排序|observe 预设 TypeError，手工卡，无真实修复|
|K5 [同文件:135–165,189–258](../tests/migration/test_codemeepo_knowledge.py#L189)|失败不导出、冲突失效、混合改动过滤|手造记录或替换翻译；220–235 仅配置 PILOT_TEST_IMAGE 才真实 Docker 检查，翻译仍替换|
|W1 [test_codemeepo_workspace.py:44–53,67–126,149–182](../tests/migration/test_codemeepo_workspace.py#L67)|案例、续跑、复验、无自动维护|默认替换翻译和两处 validate；条件 Docker 仍替换翻译|
|W2 [同文件:249–284](../tests/migration/test_codemeepo_workspace.py#L249)|本地/共享、批准、幂等、读回 reviewed|相同 ws、args 和项目，只换 config_ref；翻译与校验均为桩|
|R1 [test_component_retrieval.py:423–474](../tests/stage_06_retrieval/test_component_retrieval.py#L423)|独立检索调用参数|FakeBackend、FakeContainers、替换 validate_selection；model_calls=2 为常量|

## 产物消费和优先级

- **P0 来源与兼容性**：实际 S 发布物和 methodology-1 分开验，不以手工 schema 8 代替。K:31–36 只读审计文件，不走 A:95–136 完整子包校验。先处理错绑与缺证。
- **P0 因果证据**：C:197 common_refs.json、379 retrieval.json、K:284 hot/rules.json 是投影；实时消费 context、hits、state.hot，续跑读 C:150–168 plan/state 并重建上下文。review_candidates.json 确由 E:85 读取。关闭 knowledge、空 knowledge、仅普通库、再加审核经验分别运行，另做异项目盲测。留存脱敏模型请求 ID、工具结果、版本、补丁、独立 Oracle 与反例，人工核对采纳。K=0 仅断直接命中，R:51–80 仍可能经规划传参考，不是无库对照。
- **P1 复杂经验及撤回**：W:265–288 更新案例结果，但 E:47–65 解析已发版本只验包自身，不回查原案例；应验证复验失败后旧共享规则停用。未验证前不宣称在线经验演化或 L5。

阅读边界：按 e648d09 Git 对象逐行阅读 CodeMeepo 的 knowledge、experience、controller、workspace，工作区 workspace_extract、libraries、corpus、shared，component_build/pipeline、extraction/service、library_publish/artifacts，测试 test_codemeepo_knowledge、test_codemeepo_workspace、test_workspace_extract。对 review、迁移分发、抽取 runner、methodology 流水线及发布、独立 retrieval 服务及测试按调用段核对；未逐行穷尽语言后端、候选召回内部、验证器、独立检索提交/选包、旧发布分支、方法库内部及全部外围测试。本卷不能证明上述目录已全文审完。
