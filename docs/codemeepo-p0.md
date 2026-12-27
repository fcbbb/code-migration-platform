# P0 验收追踪表

审计对象 e648d09，审计文档 f90621a。以[总报告](codemeepo-audit.md)为基线。测试通过不等于模型能力通过。

|编号|要求和退出条件|当前证据 / 未完成项|
|---|---|---|
|P0.1|冻结审计文档，排除本地附件和隔离树|f90621a，仅五份报告|
|P0.2|每项有编号、退出条件、证据或缺口|本表；后续随验收更新|
|P0.3|试跑成功不得生成正式结果、案例或可发布经验|[工作区测试](../tests/migration/test_codemeepo_workspace.py) test_unapproved_run_is_experimental；脚本翻译与模拟门禁|
|P0.4|正式配置拒绝摘要缺失、无效、可写、来源漂移；批准后可交付和复验|[Oracle 测试](../tests/migration/test_codemeepo_oracle.py) test_review_lock_and_inputs、test_approved_suite_to_delivery_and_offline_replay；工作区 test_invalid_source_binding_rejected。真实 Docker、模拟模型；仅可信工作区审批约定|
|P0.5|核对预期、发现、执行、失败和跳过 ID，零发现及漏跑不得正式通过|[pytest 反例](../tests/migration/test_codemeepo_unit.py)及[冻结测试](../tests/migration/test_codemeepo_oracle.py)；真实 Docker 临时样例 2→1 退出 0 仍拒绝。普通命令仅检查退出码，不能证明套件完整|
|P0.6|回滚、回补及恢复后保留历史门禁，逐 ID 核清未决义务，分列模型与验证预算|[回补测试](../tests/migration/test_codemeepo.py)覆盖重引入、一次回补、历史义务和缺失门禁；报告记录验证预算，[独立网关](../src/component_method/workspace/codemeepo/benchmark.py)绑定运行账本，按次数和服务端保证的单请求总 Token 上限预留；[离线测试](../tests/migration/test_codemeepo_benchmark.py)覆盖拒绝直连、换账本、超限、取消与用量缺失|
|P0.7|分别验证 host 和 Docker 契约，隔离要求不得降级|[双平面检索测试](../tests/stage_06_retrieval/test_component_retrieval.py)显式指定平面，严格模式拒绝 host；检索后端为替身，未证明真实检索隔离|
|P0.8|按运行、尝试、请求关联脱敏工具结果与下一步动作，明确替身和真实调用|[脱敏轨迹测试](../tests/migration/test_codemeepo_evidence.py)覆盖迁移期调用与失败；草稿调用摘要随审批冻结并在加载时校验；[DSH 双平面测试](../tests/agent_runtime/test_dsh_real_integration.py)验证 Host 请求来源关联、Docker 工具事件和后续请求结果摘要一致；尝试 ID 关联文件变化与门禁，未证明模型采用或服务端来源|
|P0.9|在原始 e648d09 与修订版分别留存真实成功、修复和阻断证据|[双模块样例](../tests/fixtures/codemeepo/parcel)完成 Docker 源端录制；[离线双版本对照](codemeepo-offline.md)覆盖多层依赖、状态、追加写、异常、修复和阻断，使用脚本 Translator；真实对照未执行，需获授权的样本、模型服务与预算，按[验收方案](codemeepo-audit.md#L61-L68)执行|
