# CodeMeepo 迁移使用手册

[实施计划](codemeepo_migration_plan.md) 现提供 DSH `migration_run` 的显式 `codemeepo` 模式，以及两个内部 Python 入口。`run_pilot` 执行固定计划，`run_auto` 为 Python 原地迁移生成计划并做结构审计。两者均依赖可信操作者提供的独立 CLI 黑盒用例和验证命令，内部 Python 入口本身不发布或收录案例；DSH 工作区适配器负责交付。

## 如何选择运行路径

- **现有接口升级**：使用 `run_auto` 或 DSH 的显式 `codemeepo` 模式。默认保留业务代码，至少配置构建、单测及独立行为用例。
- **对应架构图的重建路径**：先用已有抽取流程发布普通库。准备工作区外的规格，按 [独立 Oracle](#独立-oracle先录制再批准) 生成草稿；没有可靠测试时改用规格驱动分支。建议在生成草稿前确定 `config.skeleton`、`incremental_unit`、`semantic_review`、`knowledge` 和 `total_attempt_budget`。审查范围和预期后登记新配置，在 DSH 中启动。终验和审计通过后另行批准经验归档。
- **边界**：本实现支持同路径、同限定名的 Python 迁移，不提供跨语言映射。默认不开启额外的模型分析；开启后须授权模型读取范围内源码。语义审计安排在全量验证后，追加修复后重复全量门禁与审计。经验仅自动提炼可由语法树验证的调用名替换。性能基准与优化暂不启用。

## DSH Web 和终端

**使用前提**：使用已加载新版插件及 Python 代码的 DSH 服务。仅支持可信工作区、非 root 用户及用户组、本地 Docker、可供 Docker 挂载的工作区和临时目录。选择可用的 DSH 模型；实际迁移会将任务材料发给配置的模型提供商。请在本地由操作者准备配置，不要将预期输出、测试正文、凭据粘贴到聊天里。配置由工作区权限保护，不等同于对拥有本地文件访问权的用户保密。

### 交付资格

- 下方手工配置未绑定源摘要和审批时，仅供试跑（`delivery_mode=experimental`）。试跑仍可能调用模型、产生费用。候选通过后返回 `experimental_complete`，保留任务和报告，不发布结果、不登记案例、不能正式复验或归档经验。
- 正式交付请先按后文“独立 Oracle”生成、审核并冻结配置，用新运行验证。`delivery_mode=verified` 只表示具备正式验收资格，成功以 `status=passed` 和交付路径为准。审批依据是可信工作区内的只读配置及内容摘要，不是审批人数字签名。字段残缺、摘要无效、文件可写或来源不符时拒绝，不降级成试跑。
- 旧任务缺少交付模式标记，不能直接续跑或新归档经验；请用冻结配置新建任务。旧的正式 pytest 配置若没有 `unit_ids`，必须重新生成并审批后新建任务，不能直接复验。其他源绑定有效的旧结果仍可按原配置复验。

### 一次性配置

示例工作区：`projects/demo/main.py` 初始为 `print('ready')`。新建 `.agent/codemeepo/square.json`，将下面的镜像占位符替换为本地 Python 工具链镜像完整 ID（`docker image inspect <镜像> --format '{{.Id}}'`）。配置名为去掉 `.json` 的文件名，仅允许 1–64 位英文字母、数字、下划线和短横线；单仓库工作区将 `project` 改成 `.`。`.agent` 不进入项目快照。

```json
{
  "scenario": "upgrade",
  "project": "demo",
  "config": {
    "image": "sha256:<64位镜像摘要>",
    "brief": "无参数打印 ready，传入一个整数时打印其平方。",
    "build": ["python3", "-m", "py_compile", "main.py"],
    "unit": ["python3", "-c", "import main"],
    "smoke_tests": ["start"],
    "attempt_budget": 3,
    "parity_budget": 2,
    "knowledge": {}
  },
  "cases": {
    "start": {"argv": ["python3", "main.py"], "stdout": "ready\n"},
    "square": {"argv": ["python3", "main.py", "-5"], "stdout": "25\n", "covers": ["main.py"]}
  }
}
```

示例中 `unit` 只是导入检查，真实项目请改成单测命令。此处是手工配置路径。也可先录制源端行为或按规格生成独立契约，再审批注册。多文件项目的每组依赖都需要门禁；用 `exclude` 明确排除不应迁移的测试文件。启用组件库时，**DSH 配置**只接受当前工作区相对版本路径 `libraries/general/<项目>/versions/<版本>` 和 `libraries/migration/<场景>/versions/<版本>`，不是后文内部 API 的绝对路径。

### Web 会话

1. 打开工作区会话，在“共性组件”页查看配置名。该页显示最近 10 次 CodeMeepo 运行，展开查看运行 ID、进度、对齐缺口与结果路径，点击刷新更新。启动操作在会话中执行，不是页面上的执行按钮。
2. 发送“请用 CodeMeepo 迁移项目 demo，场景 upgrade，使用配置 square”。对应工具参数为 `{"scenario":"upgrade","project":"demo","mode":"codemeepo","config_ref":"square"}`。不传 `instructions`、`skip_validation` 或版本覆盖。后台 `job_output` 可查看作业输出；`jobId` 与日志中 32 位的 `run_id` 不同。
3. 可要求“查询 CodeMeepo 运行 <run_id> 的状态”（`codemeepo_status`），中断后要求“继续 CodeMeepo 迁移项目 demo，场景 upgrade，配置 square，续跑 ID <run_id>”（`resume_run_id`）。复验请提供场景、任务名和运行 ID，使用 `migration_validate`，不指定 `image`、`command`。

### 终端

```text
/inspect
/codemeepo run upgrade demo square
/codemeepo status <run_id>
/codemeepo run upgrade demo square <run_id>
/codemeepo validate upgrade demo <run_id>
```

这些是不同操作，不必顺序执行。项目和任务参数不含空格；项目为 `.` 时任务名默认为工作区目录名。运行和复验会请求确认，状态和复验不需要配置模型。终端同步等待运行结束，另一终端可查看同一工作区的进度。

### 发布及恢复

- 原项目不变。只有正式模式下代码发生变化、全套验证和对齐审计通过且没有延期项，才将候选副本发布到 `results/migrations/<场景>/<任务>/<run_id>/`。在 `reports/migrations/<场景>/<任务>/<run_id>/` 查看 `run.json`、`parity.json` 和 `checks/`。详细证据保留在 `.agent/tasks/<run_id>/codemeepo/`。
- 恢复使用原始快照和同一配置，支持已发布副本存在但记账未完成的恢复。终态失败不会重置预算；更换配置或重新开始需要新运行。已交付项目只能复验，复验不调用翻译模型，重新检查全部用例和结构，配置或结果变更会被拒绝。
- 通过后只收录工作区本地验证案例，不自动发起后台模型抽取或更新共享库。复验失败的案例不再通过可用性检查。经验规则仍单独待审。

## 内部 Python 入口

## 准备

使用非 root 用户及用户组、本地 Docker 和已有的含 Python 3、Bash 的工具链镜像。`PILOT_TEST_IMAGE` 设为 `docker image inspect <本地镜像> --format '{{.Id}}'` 的完整结果。真实翻译沿用 DSH 的 `MODEL_NAME`、`OPENAI_API_BASE`、`OPENAI_API_KEY` 和运行时配置，会向配置的模型服务发送任务内容；请仅使用获准的源码。

在项目外创建独立运行目录 `pilot-run`，把可信、无密钥且无链接的源码副本放在 `pilot-run/before/`。不要复制整个工作区。下例假设副本只有 `main.py`，初始内容为 `print('ready')`。脚本、测试预期和配置必须放在 `before` 外。使用已安装本项目的 Python 环境运行：

```python
import os
from pathlib import Path
from component_method.workspace.codemeepo import run_pilot

run = Path('pilot-run')
plan = {
    'image': os.environ['PILOT_TEST_IMAGE'],
    'build': ['python3', '-m', 'py_compile', 'main.py'],
    'unit': ['python3', '-c', 'import main'],  # 仅示范导入检查，真实项目换成单测命令
    'attempt_budget': 3, 'final_repair_budget': 1,
    'milestones': [
        {'id': 'M0', 'instructions': '无参数启动打印 ready，保留现有行为。',
         'write_paths': ['main.py'], 'introduced_tests': ['start']},
        {'id': 'M1', 'instructions': '传入一个整数时打印它的平方，兼容无参数模式。',
         'write_paths': ['main.py'], 'introduced_tests': ['square']},
    ],
}
cases = {
    'start': {'argv': ['python3', 'main.py'], 'stdout': 'ready\n'},
    'square': {'argv': ['python3', 'main.py', '-5'], 'stdout': '25\n'},
}
state = run_pilot(run, plan, cases)
print(state['status'], run / state['snapshot'])
```

- 仅在异常中断后用原参数加 `resume=True`。正常终态不会重新执行。源文件内容、计划、镜像 ID 或用例改变需要新目录。
- 构建、单测、每个 Oracle 用例分别运行在新副本中，不共享编译产物。需要编译的任务须在各自命令内构建。构建和单测只检查退出码，务必配置零测试时返回失败的命令。黑盒逐项比较 `exit`（默认 0）、`stdout`、`stderr`（默认空），适合短文本输出。
- `write_paths` 是精确相对文件名，不支持 glob，校验的是提交时的文件内容差异，不是系统调用权限。不要把不可修改的测试列为可写。M0 失败直接终止；其余失败默认回滚并合并回补一次，终验始终执行全部用例。
- `codemeepo/state.json` 保存状态、延期、尝试和候选相对路径，`codemeepo/attempts/` 保存各次完整副本及报告。预留足够磁盘。`verified_candidate` 仅表示有文件变化且固定检查通过；`unchanged` 表示无内容变化；`failed` 表示未通过。不能把失败时的快照当作交付物。

## 自动规划与严格 1:1 结构审计

使用上面的 `main.py` 示例和相同的环境配置，但在**新目录**准备 `before/main.py`，用下面的代码替代手写 `milestones` 和 `run_pilot` 调用。`cases` 沿用示例中 `start`、`square` 的命令和预期输出。

```python
from component_method.workspace.codemeepo import run_auto

config = {
    'brief': '传入一个整数时打印它的平方，兼容原有无参数启动行为。',
    'image': os.environ['PILOT_TEST_IMAGE'],
    'build': ['python3', '-m', 'py_compile', 'main.py'],
    'unit': ['python3', '-c', 'import main'],
    'smoke_tests': ['start'],
    'exclude': {},
    'parity_budget': 2,
}
cases['square']['covers'] = ['main.py']
state = run_auto(run, config, cases)  # 中断后使用相同输入并加 resume=True
```

1. `raw_inventory.json` 记录文件摘要、Python 符号、显式导入和解析错误。`exclude` 是经操作者审核的相对路径到非空理由的映射，例如 `{'tests/test_app.py': '原有验收测试，不参与翻译'}`。排除仅影响规划，文件仍在副本中；不能用它隐藏测试。未排除的解析错误、同一作用域重名定义均会阻断。非 Python 文件列入清单但不迁移。
2. `scope.json` 固定范围，`analysis.md` 和 `milestones.json` 说明顺序。M0 保留原有实现并检查启动；之后按本地显式导入排序，循环依赖合并为一组。每个非启动测试要用 `covers` 声明源模块路径，在最后一个相关组引入。每组必须有独立门禁，否则需补用例。模块声明不是实测覆盖率。
3. `plan.json` 使用同路径、同限定名的唯一目标；不允许改名、拆合或改变签名。全量测试通过后生成 `parity.json`，逐项比较模块、类、直接定义的函数和方法，检查种类、签名、装饰器及常见空桩。`missing/stub/partial/uncertain` 都不能放行。发现缺口时追加 P1、P2 等修复步骤，保留 `plan-N.json` 和 `parity-N.json`，重跑全量用例及审计。`parity_budget=0` 表示只审不修；耗尽仍有缺口返回 `failed`。
4. 这是静态结构匹配，不是语义等价证明。动态导入、运行时注册、条件分支内的定义、函数内嵌套定义与复杂包查找规则需要人工核查。抽象方法、重载、属性访问器或合法的空函数可能触发保守阻断。适用于保留接口的小型 Python 项目，不适用于需要改签名或移动文件的任务。

## 可选：组件参考与在线经验（仅 run_auto）

在调用 `run_auto` 前设置 `config['knowledge'] = {}` 即可启用本次运行的经验提炼，不需要任何库。不传此字段则保持原行为。需要外部参考时使用如下配置，路径指向包含 `manifest.json` 的可信、固定版本目录，必须与运行目录互不包含。示例路径及摘要需要替换；没有人工审批时省略 `approved_migration`。

```python
config['knowledge'] = {
    'general_library': '/workspace/libraries/general/demo/versions/<version>',
    'migration_library': '/workspace/libraries/migration/upgrade/versions/<version>',
    'approved_migration': {'component-001': '<人工复核过的 audit_file 原始文件 SHA-256>'},
    'retrieval_top_k': 3,
}
```

- **参考锚定**：读取 schema 7/8 的清单和审计 JSON，不执行库代码、不挂载整库。普通组件按 `members[].file_id`、`unit_id` 对应路径、符号类型和限定名（例如 `function:parse`、`method:Foo.run`）。显式标记未审核的普通库不可用；没有匹配的组件不注入。操作者应确认普通库来自当前项目的适用版本。`common_refs.json` 记录参考、未绑定 ID、可检索历史和版本摘要。`plan.json` 的 `common_ref_ids` 记录各里程碑的关联。
- **历史经验**：现有直接发布的迁移组件不代表已经审核。请人工检查 `audit_file` 的适用性与敏感内容，再按 bundle ID 和该文件的 SHA-256 逐项确认。摘要只是版本锁，不替代审查。配置、清单或审计内容变化需新建运行。仅使用摘要、入口名及限制等提示，不把组件当作验收依据。真实翻译时选中内容会进入模型提示，请只提供允许发送的材料。
- **检索**：M0 不注入。之后按当前文件中的旧 API 调用匹配热经验，修复时优先同一失败层，再考虑当前路径的普通参考和命中 API 词的已确认历史卡片。三者共用 Top-K（默认 3，0–10；0 禁止注入，仍可提炼），实际命中写入每次翻译的 `retrieval.json`。这是基于名称的提示，不能证明不同模块中的同名 API 含义相同。
- **在线提炼**：普通行为里程碑通过后，只从其新增且已执行用例声明覆盖的文件提取规则。要求该文件通过结构检查，前后 AST 除一种调用名替换外完全相同。例如 `legacy(x)` 改为 `modern(x)`，参数或其他逻辑同时变化则不提炼。规则记录来源尝试、文件摘要与最近失败层，不复制隐藏预期或源码正文。同一旧调用出现不同目标会隔离，证据文件变化会使旧规则失效。
- **回流边界**：`state.json` 是恢复依据，`hot/rules.json` 是本次运行的规则和冲突列表。仅当全量验证及结构审计通过、源码有变化且仍有规则时，才写出 `review_candidates.json`，状态为 `pending_review`。它不是已发布的迁移库，不会自动写案例、修改共享库或在其他运行中复用。

## 无模型回归

在仓库根目录设置上述 `PILOT_TEST_IMAGE` 后执行 `.venv/bin/python -m pytest tests/migration`。不设置时跳过要求本地镜像的 Docker 集成测试。测试使用脚本化翻译响应，不需要模型凭据。

## 独立 Oracle：先录制再批准

操作员可在工作区外准备 `spec.json`，沿用上面的 `project/scenario/config`，保留固定 `image` 和 `brief`。工具默认执行 compileall，有测试文件时默认运行 pytest；无测试时请明确提供可执行的 `unit`。显式 `cases` 是独立规格契约，不从源端覆盖预期。可用 `probes` 数组提供待录制的 `argv`、`covers` 和可选 `symbols`。只运行已审核的可信项目和命令。

```bash
ORACLE=component_method.workspace.codemeepo.oracle
.venv/bin/python -m "$ORACLE" --workspace "$WS" --spec /path/spec.json --draft /path/draft.json
# 在本地逐项核对参数、输出、排除理由与覆盖，确认后使用上一步打印的摘要
.venv/bin/python -m "$ORACLE" --workspace "$WS" --draft /path/draft.json --approve "$SHA" --ref square
```

自动探针支持 Python 顶层公开同步函数，从源测试直接导入调用的字面量、简单参数类型和默认值构建输入，比较两次独立 Docker 执行结果。默认启动探针只检查构建；真实启动行为应另配 `smoke_tests`。类型生成仅适用于普通 JSON 输入输出，不应直接用于有外部副作用的函数。可设 `discover:false` 关闭自动探针。源端输出只是候选基准，不保证符合新规格；输入不充分时需补充契约。批准后以新名称只读保存，不覆盖旧配置；摘要和文件权限用于检测漂移，不替代操作系统权限隔离。原项目变化须重新录制。运行目录 `oracle_manifest.json` 不包含命令或预期。

## 可选的只读模型角色

`config.semantic_review: true` 开启 Analyzer、Planner 和逐文件 Parity 审核，默认关闭。开启时会将范围内源文件、目标文件和规划材料发送到当前配置的兼容 Chat Completions 服务，请先确认授权、清除敏感内容、排除不适合发送的文件。服务须支持 JSON 对象响应。模型无工具、文件写权限和私有 Oracle 参数。Analyzer 解释静态结构，Planner 只补充实施建议，不能更改控制器决定的顺序、范围和测试。最终对每个结构匹配的 ID 要求明确结论和证据；部分实现或不确定项触发修复，缺少 ID 或无效响应阻断本轮，修正环境后可续跑。复验重新执行独立测试、结构检查，并校验同一快照的原语义证据，不重新调用模型。模型审核不是等价性证明；大模块可能超出模型上下文。

## 审核与归档跨运行经验

只适用于已发布、全量复验记录有效并存在候选的工作区任务。由操作者在本地检查 `review_candidates.json`、尝试报告和适用条件。命令只预览，第二次提交相同范围的审批摘要才写入；共享时两次都须显式加 `--shared`，会向所有共享工作区公开场景、调用名与修复层，请先确认授权。

```bash
EXP=component_method.workspace.codemeepo.experience
.venv/bin/python -m "$EXP" --workspace "$WS" --run-id "$RUN"
.venv/bin/python -m "$EXP" --workspace "$WS" --run-id "$RUN" --approve "$APPROVAL"
```

归档使用独立的 `.agent/codemeepo-experience/<场景>/<版本>.json`，不改变普通组件库和迁移库的激活指针。将返回的 `version`（共享版本含 `shared:` 前缀）放入**新配置** `config.knowledge.experience_versions` 数组。新任务按原 API 精确匹配，并优先使用当前运行的热规则；版本冲突、跨场景或摘要不一致时阻断。发布是经审批的不可变快照，后续发现问题需从新配置中撤下相应版本，不自动更新其他工作区。

## 跨模块骨架模式

默认对源码副本做原地升级。若要从空业务逻辑重建，使用 `config.skeleton: true` 并提供独立的 `incremental_unit` 参数数组（例如仅导入目标模块的命令）。控制器在新目录生成所有范围内 Python 文件的接口骨架，保留显式导入、类、方法、函数和注解，函数体改成 `raise NotImplementedError()`。不修改原始快照。M0 先运行构建、增量测试和启动用例，失败才请求修复。后续 Translator 在 `/original` 只读查看源码，只能在 `/workspace` 编辑目标。未迁移部分仍是桩，因此增量命令应只检查已具备的接口，完整 `unit` 在回补、终验和复验执行。装饰器、默认参数或继承依赖运行期常量时可能需要 M0 修复；本模式适合小型 Python 模块，不自动保证框架初始化行为。

## 无可靠测试：规格驱动的独立编写

构建草稿时可以在 `spec.json` 顶层增加 `contract`（明确的输入输出、边界和异常规格），并可选 `suggest_scope: true`。这两个选项使用本地环境中的 `OPENAI_API_BASE`、`OPENAI_API_KEY` 和 `MODEL_NAME`，仅在已授权发送相关数据时启用。Scoper 接收文件名和迁移说明，只可提交已知模块及排除理由，需在批准草稿前检查 `config.exclude`。独立 Oracle 作者只接收规格和公开顶层同步函数签名，不接收目标实现、录制结果或已有测试。它只能返回 JSON 输入及期望结果；控制器固定调用驱动，不允许模型提交命令。适合无副作用的 JSON 函数；函数打印、参数变更或复杂类型请改用手工契约。指定 `contract` 默认关闭自动源行为录制，避免新旧行为冲突。源项目仍需要可执行的 `unit` 基线检查，显式规格的正确性由审批人把关。

## 调用图和参考范例

`raw_inventory.json` 与 `call_graph.json` 记录词法调用点、行号和候选目标 ID，支持常见直接调用、导入别名和 `self`/`cls` 方法。动态派发、同名遮蔽和嵌套作用域可能造成遗漏或误判，调用图仅辅助分析，不决定验收结果。普通参考附源符号签名契约；开启语义角色且匹配普通库时，Reference author 基于这些契约生成 Python 使用范例，供 Planner 和 Translator 参考。范例随计划固定，续跑不重新生成，也不会作为测试执行。

## 修复反馈和交付证据

`config.total_attempt_budget` 可设为正整数，限制所有已判定尝试的总数，含 M0、修复、回补和终验，不是模型调用或计费上限。验证失败时只传固定异常类别或输出不符等标签，不传完整日志；同 API、同错误类别的修复卡优先。每次完成后工作区报告目录的 `report.json` 提供逐次门禁、失败 ID 和证据目录，`skips.json` 记录历史跳过和当前延期；`run.json` 才是发布和最近复验状态。`report.json` 中的候选状态不替代交付状态。


### P0：如何阅读验收证据

- 推荐在固定镜像中预装 pytest，使用 `unit: ["python3", "-m", "pytest", "-q", "tests"]`。也识别直接的 `pytest` 命令（使用镜像的 python3 导入 pytest）。源端执行后把非空且唯一的 `unit_ids` 写入草稿，审批前逐项核实。其他命令（包括 shell 包装器）标为 `command`，不证明测试数量或完整性，正式结果需另查 `unit_kind`。使用可信测试和普通单进程 pytest；采集钩子与被测代码在同一进程，不是独立可信证明。
- 报告 `unit_evidence` 对比发现、执行、通过和 teardown 完成清单；跳过、失败、取消选择、漏项或新增项均不能通过。pytest 内部错误、参数错误、证据缺失或损坏阻断本次验证，不当作业务错误修复。骨架普通里程碑用独立增量命令，终验和复验恢复完整清单。参数化 ID 可能含业务数据，报告按私有材料保管；修复反馈不传该证据对象。
- `codemeepo/report.json` 的 `validation_budget` 按已判定轮次统计，不代表模型请求上限。各轮 `deferred_before/after` 记录尚需回补的 Oracle ID；后续重引入且通过的义务不重复回补。终验仍执行全量门禁。
- `codemeepo/invocations/*.json` 记录迁移期角色调用、时间、输入输出摘要、可用用量和 Translator 工具摘要。`returned` 只表示调用返回，`provenance=unverified` 不证明真实模型、工具结果被采纳或任务验收成功。此目录不包含 Oracle 草拟阶段调用，不改变原有 DSH 原始日志的保密要求。
- 独立组件检索 Python API 中，需要仓库屏蔽时显式传 `RetrievalRequest(..., require_repository_masking=True)`。host 不提供 Docker 屏蔽，严格请求在准备输出前拒绝；默认仍允许 host。该选项不是 CodeMeepo 在线 Top-K 配置。


## P0 离线基线与请求预算

**执行前必读**：本文所有会调用 CodeMeepo 模型角色的命令（包括草拟、迁移与续跑）均须用下方网关包装。纯录制、审批和离线复验不需要模型。另见[双版本脚本对照](codemeepo-offline.md)。

[parcel 样例](../tests/fixtures/codemeepo/parcel)包含费率计算、报价格式化和边界测试。使用已存在的本地镜像，无需模型：

```bash
PILOT_TEST_IMAGE=$(docker image inspect python:3.12-slim --format '{{.Id}}') \
  python -m pytest tests/migration/test_codemeepo_benchmark.py -rs
```

在可信工作区外保存账本。下面是本地模拟服务的调用模板；设置 `OPENAI_API_BASE` 为已启动的 `http://127.0.0.1:端口/v1`，`MODEL_NAME` 与服务一致。命令需要继承网关下发的环境变量，不要在子进程中重新加载服务配置。

```bash
python -m component_method.workspace.codemeepo.benchmark \
  --ledger "$LEDGER" --requests 20 --token-threshold 50000 --context-limit 16384 -- \
  python -m component_method.workspace.codemeepo.oracle \
  --workspace "$WORKSPACE" --spec "$SPEC" --draft "$DRAFT"
```

只有启用 `suggest_scope` 或提供 `contract` 时草拟才调用模型。相应证据在 `.agent/oracle-drafts/<draft_id>/codemeepo/invocations/`，请与冻结配置一起保留；加载时检查 `config.oracle_trace` 的清单和摘要。迁移期清单在运行目录的 `codemeepo/report.json`。无模型草拟不产生调用记录。

- 同一实验的草拟与迁移命令可分次使用相同账本和参数。请求串行转发，先占用次数再发出，缺少有效 `usage.total_tokens` 或中断时停止后续转发。仅支持 Chat Completions JSON 和带 `[DONE]` 的 SSE；网关缓存完整响应再返回，不适合测首字延迟。
- `--context-limit` 是上游保证的**单次总计费 Token 上界**（含输入、输出、工具和推理开销），不是手填期望输出长度。示例数值仅适用于有该保证的模拟服务。每次请求前必须能预留完整上界，余量不足则不发送；只接受单候选，返回后按实际用量结算并释放差额。已发送的请求不因取消而退款，未知用量冻结账本。若上游违反上界，记录实际消耗并冻结，无法撤销已产生的费用。无法确认上界时不要启用外部服务。该策略不是精确分词或独立的费用担保。
- 七个角色通过回环网关换取单次调用凭据，结束时撤销。运行目录的 `budget.json` 绑定账本 ID，续跑不能换账本。请在可信位置保存账本，旧格式不直接兼容；不要删除、回滚或复制运行状态来重置预算。独立草稿与迁移如需合并计费必须指定同一账本。CLI 输出各角色的请求次数和已知用量。其他模块和外部进程不在控制范围内。仅在授权后才可用 `--live` 和 HTTPS 上游；来源仍记为 `external_unverified`。
- `invocations/*.json` 的 `requests` 按角色、运行和尝试记录请求 ID 和摘要。`tools` 中的 `request_id`、`next_request_id` 连接工具事件和第一次回传；`matched` 表示 ID 与结果摘要一致，输入摘要另看 `input_matches`。缺失、重复 ID 或结果不同不视为验证成功。历史消息可能重复出现；无后续调用的末次提交可能没有回传。`report.json` 通过 `attempt_id` 关联该轮 `changes`（相对本次编辑前的文件摘要）与 `check`，不推断是哪条工具命令造成了修改，也不证明模型采纳结果。
