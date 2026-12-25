# CodeMeepo 最小闭环试用

这是 [实施计划](codemeepo_migration_plan.md) P0–P2 的内部 Python 入口，不是 `migration_run` 的新参数。只接受可信操作者提供的固定线性计划、文件范围和 CLI 黑盒用例。暂不自动规划、做语义对齐、发布或收录案例。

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

## 无模型回归

在仓库根目录设置上述 `PILOT_TEST_IMAGE` 后执行 `.venv/bin/python -m pytest tests/migration`。不设置时跳过两项 Docker 集成测试。测试使用脚本化翻译响应，不需要模型凭据。
