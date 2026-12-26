# DSH 执行内核与 Translator 真实性审计

基线 e648d09；对照原图 1B、2 的写代码与修复路径。只读静态审计，未启动应用、Docker、测试或模型。代码以目标提交的 Git 对象为准；另查主工作区已安装的 DSH 与编译插件，二者是本机快照，不是某次运行的证明。该提交未检出跟踪的 dsh_events.jsonl、trajectory.json、dsh_session.json；不排除工作区外另有证据。以下全部节点的**真实模型运行证据均为无法确认**。不将任何节点列为“完整实现且经过真实验证”。

**结论：Translator 有 L3 代码路径，不是仅拼提示词。** 模型可以选择命令、读写候选、从工具反馈决定下一步；也可无工具直接结束。重试和重新验证由外部 L1 控制器触发，不能据此认定 Translator 自主掌握规划或已经达到 L4。当前任务配置关闭内置规划与子代理；没有从该链证明 L5。DSH 的 Submitted 不等于迁移通过。

## 调用链索引（从入口到返回，供矩阵逐行引用）

以下 Python 相对 src/component_method/；W = workspace/，C = workspace/codemeepo/，A = agent_runtime/；D = dsh/node_modules/@deepseek-ai/，其中包名后省略 /lib/index.js，除非另列路径。安装版本见 D/dsh/package.json:4、D/dsh-agent-loop/package.json:4，均 0.2.2-rc.1。

1. **入口 E**：workflow/workspace_migration.py:95–119（默认 auto，显式 codemeepo，须项目，禁覆盖镜像/命令）→ W/migration.py:171–177,250（auto 另走 direct/batch）→ C/workspace.py:21–25,62–80,134–145 → C/controller.py:116–143,218–251 的 run_auto → _run → _advance；固定 pilot 从 :111–113 直接进入 _run，非工作区自动规划。:332–362 选择里程碑、累计测试、重试或缺口计划；首次 final 和骨架 M0 不调用翻译，已有 candidate 恢复也跳过写入。
2. **输入 I**：C/controller.py:361–390 复制上一候选/快照，按条件传只读原仓；有 context 才调用 knowledge.retrieve，落 retrieval.json **同时**将内存 hits 放入首个 selected 项；:84–108 的 _translate 只把 id、指令、写集合、测试 ID、previous_check 和非空 reference_data_only 传作任务。调用 migration._agent(folder, **None**, docker spec)，未传通用 library 实参；W/migration.py:55–66 的 /library 与 /examples 挂载不能据此算入 CodeMeepo。提示可见不代表实际复用。
3. **进程 P**：W/migration.py:50–82,88–108 → DshHeadlessBackend.validate_runtime → Docker 非 root、无网络、只读根、/workspace 可写、按条件 /original 只读 → invoke → AgentRunRequest(role=task, profile_name=component-method-task, submission_mode=none, step_limit=None，命令 120 秒、总计 1500 秒)。A/dsh_headless.py:23–31,79–111,151–174,176–229,290–357,433–542 → minimal env → 校验 Node 与声明的 DSH 版本、文件 → 初始化 headless、插件链接 → Popen(dsh --profile … --patch … --json -)，stdin 送任务；环境含系统提示、模型和路由。:151–174 预检使用实例的 profile_patch，:290–308 启动则优先请求明确的 task 配置；仅预检成功不能证明 task 配置加载成功。
4. **模型 M**：dsh/profiles/component-method-task/cordis.patch.yml:5–46 配置 component-method、openai-completions、环境指定 URL 与模型；禁用自带 DeepSeek 路由并不等于禁用模型。D/dsh-headless:336–365 创建代理、followup → D/dsh-agent-loop:1338–1346,1455–1533,1668–1709 注册工厂、创建 ReactLoopAgent → :564–575,618–633,651–684,724–798 唤醒、turn、preStep 解析工具、step → :833–885,986–1017,1078–1092 组装历史及工具，preparedCall.stream 或 llm.stream → D/dsh-llm-pi-ai:11,763–764,836,2025 的 streamSimple → dsh/node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js:194–204 调 client.chat.completions.create。:921–940 的请求重试不是迁移修复。URL 可指向模拟服务器，静态代码只能证明可发出请求。
5. **工具 T**：D/dsh-agent-loop:941–978 从模型回复筛 tool-call，无调用则结束，非终结工具结果返回 null 继续 step → D/dsh-tools:642 → D/dsh-tool-executor-native:15–16 → D/dsh-tools/lib/pipeline.js:28–50,386,471,492,673,199 调注册体、执行前后检查并将 tool/result 写入会话 → 下一步 :1078–1092（agent-loop）重新取消息、工具历史。task patch:48–85,96–130 禁用普通 bash、文件工具、规划模式、子代理和工作流等，:69–73 插入两个插件。
   - **T1** dsh/plugins/controlled-bash/src/index.ts:465–536 注册 controlled_bash → :345–381 限起始目录，非法值可回退 → :180–252 Docker inspect、exec、timeout、bash、取退出码 → :286–299,383–415 以 none 跳过 files/patch 提交检查，回传截断标志、输出与退出码。已安装 dsh/plugins/controlled-bash/dist/index.js:135,379,427,435 也有执行体和注册。起始目录限制不是每个文件的写权限限制。
   - **T2** dsh/plugins/agent-runtime/src/index.ts:7–62 还注册 component_check_submission、component_submit、component_validate_draft、component_validate_artifact、component_check_patch（dist/index.js:6–56 同样存在）。→ dsh/plugins/method-shared/src/index.ts:390,175,105 → python -m component_method.dsh_kernel → dsh_kernel.py:1239–1251,1297–1299 的 execute_method；例如 :400–410 校验组件输出需 OUTPUT_HOST_DIR，:413–435 是草稿规则检查。W/migration.py:69–77 未给 submission_directory；A/dsh_headless.py:240–243,268–283 允许部分宿主配置透传。不可将工具注册等同于此次可用，更不能称其为迁移 Oracle。源码与 patch:3 的“仅 controlled_bash”注释不一致，最终模型所见列表需请求证据。
6. **返回 R**：A/dsh_headless.py:550–599 → A/events.py:258–380,383–460 校验事件、按 callId 合并工具结果、按 step_end 计 model_calls；none 模式干净 final 可为 Submitted，completion_validated 仍是 false，无最低工具调用数或模型请求数校验。A/dsh_headless.py:359–431 写轨迹和 session；W/migration.py:78–82 写摘要，仅检查 status。C/controller.py:391–417 依据哈希差集事后检查写集合、存候选、调用独立 validate；:418–466 通过才更新快照，失败按预算设置反馈或停止/跳过。:218–251,353–390 下次 attempt 建新目录并带候选和反馈重新走 I；W/migration.py:69–77 未传 resume_session_id。**外层断点恢复与 DSH 会话续接不同**。在 C 目录未检出按上述 DSH 轨迹文件名消费的代码；主链消费状态、文件变化与门禁报告，不以轨迹核实模型参与。

## 节点矩阵

路径字母展开即上节完整入口、出入边与行号；“模型”指真实 API 代码路径而非运行实证。“默认”均指显式进入 CodeMeepo 后；系统全局不默认进入 E。每行测试编号见下表，均无真实模型验收记录。

|节点及原始要求|入口与路径|级别、状态|模型 / 工具 / 自主 / 多轮反馈|规则或限制；默认及主链接入|测试|缺口 → 建议 → 验收|
|---|---|---|---|---|---|---|
|按计划、参考与经验实现里程碑|E→I→P→M→T1→R|L3，已实现但未经真实验证|可调 / 有 / 命令与停止 / 有|固定字段、只注入非空命中；需写入的步骤默认走主链，知识可选|A、B、D|无法证明采纳 → 关联命中 ID、工具和 diff → 对相同输入做有无参考对照，核查目标契约、改动与隐藏用例|
|模型自主执行并根据观察继续|P→M↔T1→R|L3，已实现但未经真实验证|可调 / 有 / 有 / 有|无工具也能正常结束；主链默认支持但不强制调用|A、C、E|缺逐次服务端凭据 → 留脱敏请求 ID 与调用对应关系 → 观察自主读源码、改动、读取结果并调整的连续事件|
|隔离写代码工具，不可写 Oracle|I→P→T1→R|L1，部分实现|本体否 / 执行器 / 否 / 返回执行反馈|默认 Docker；整个候选可写，路径事后核查；T2 亦注册|B、E|未证实际工具集合 → 对迁移显式约束并记录工具清单 → 检查真实请求 tools、挂载、Oracle 不可见、原仓不变、越界差异拒收|
|辅助组件校验工具，不替代迁移验收|P→M→T2→R|L1，无法确认实际使用|本体否 / 有 / 由模型选择 / 有回传|任务配置默认注册；无固定主链调用，参数依赖运行环境|E|可用与调用均不明 → 区分任务契约，移除无关暴露或明确配置 → 逐项核对实际工具列表、调用及结果，不得以组件提交代替门禁|
|失败修复、最终回归修复|E→I→P→M↔T1→R→I|L1 状态机 + L3 写入，部分实现|写入可调 / 有 / 局部修复策略 / 有|默认每里程碑 3 次、最终 2 次修复，非自主调整计划；首次 final 只验不写|A、B、D|未证反馈实际驱动修复 → 按 attempt 关联报告、提示、补丁及复验 → 真实首轮失败后同一候选继续修、累计门禁和全量复验通过；另测耗尽不误发|
|留痕与成功判定|R→E 中状态落盘|L1，部分实现|否 / 记录工具 / 否 / 记录多轮|默认写轨迹，主链不校验调用真实性；计步非 HTTP 计数|C、D|缺独立真实性判定 → 单独标注模型、工具、迁移三种证据 → 无工具 final、模拟服务有 token、缺失轨迹均不得标为真模型通过|

## Mock 与真实覆盖（只审查测试定义，不声明执行通过）

|编号|位置与真实部分|替身及不能证明的能力|
|---|---|---|
|A|tests/agent_runtime/test_dsh_real_integration.py:14–17,125–245 设置 COMPONENT_DSH_REAL_INTEGRATION=1 后可走真实 DSH、Docker、extraction/files 及 resume；:248–279 另走 host/batch|:20–122,195–208,252–271 本地 HTTP 按请求序号预设工具、文本、usage；非真模型，两条均非 CodeMeepo。:220–224 的单工具断言不能套用到显式 task profile。|
|B|tests/migration/test_codemeepo_isolation.py:13–72、test_codemeepo_skeleton.py:32–95 依赖 PILOT_TEST_IMAGE，能检验实际 Docker 挂载与验证流程|用 Backend 替换 DshHeadlessBackend，直接 exec 固定改写、返回 Submitted；既非 DSH 选工具也非模型设计方案。|
|C|tests/agent_runtime/test_dsh_backend.py:13–228,229–282；test_dsh_profiles.py:49–74|伪 Node/伪 DSH、固定事件；另有真实配置文件存在性检查，非模型交互。|
|D|tests/agent_runtime/test_dsh_events.py:16–200,201–270,271–329|构造事件与文件；:201–229 的 none 仅 session+final 即 Submitted，明确反证该状态不足以证明模型或工具调用。|
|E|dsh/plugins/controlled-bash/test/controlled-bash.test.mjs:20–末尾；同目录 docker-integration.mjs:11–171；dsh/plugins/agent-runtime/test/plugin.test.mjs:6–19|纯函数和手工调用、可选真实 Docker（COMPONENT_DSH_DOCKER_INTEGRATION=1，files/patch）、伪注册器。无模型、无 CodeMeepo 真实任务。|

**验收顺序**：先用批准的非敏感多模块项目和真实提供方，冻结输入、模型版本、镜像、task profile 及插件摘要；以 E 启动，按 attempt 对齐提供方请求记录、去敏事件、工具输入输出、快照差异和门禁结果。再查真实失败后修复与只读离线复验；自然首轮成功只能验成功路线，不可替代失败路线。只用无敏感内容的审计摘录，不对外分发原始会话。真实性、工具使用、迁移正确性分列，各缺一项就不宣称三者均已通过。

范围说明：核读目标提交的 Python headless、任务配置、两个任务插件源码、上述测试与本机 dsh-agent-loop 主循环执行代码；其余 CLI、Agent 工厂外围、模型适配、工具管线、共享插件、Python 方法内核按调用点追踪，不声称逐行看完全部第三方依赖或全部旁支方法。未验证已编译文件与源码逐字等价。