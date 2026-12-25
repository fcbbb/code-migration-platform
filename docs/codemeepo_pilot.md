# CodeMeepo 最小闭环试用

这是 [实施计划](codemeepo_migration_plan.md) 的内部 Python 入口，不是 `migration_run` 的新参数。`run_pilot` 执行固定计划，`run_auto` 为 Python 原地迁移生成计划并做结构审计。两者均依赖可信操作者提供的独立 CLI 黑盒用例和验证命令，均不发布或收录案例。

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

在仓库根目录设置上述 `PILOT_TEST_IMAGE` 后执行 `.venv/bin/python -m pytest tests/migration`。不设置时跳过四项 Docker 集成测试。测试使用脚本化翻译响应，不需要模型凭据。
