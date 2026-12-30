# Common Component Extraction Method

本仓库提供 Web、Agent、源码扫描、组件抽取、检索与验证能力。源码、任务、组件库和运行结果由工作区持有，不随软件升级覆盖。

## 部署与备份

```text
bundle/
  web/                     本仓库，目录名可自选
  workspaces/              默认在仓库同级，可用 --workspaces-root 指定
    default/               初次启动的空工作区
    my-project/            在 DSH 中打开这一层，不要打开整个集合
  .dsh-home/               本机平台状态，可能含凭证，不属于项目备份
```

在 `web/` 运行 `./tools/start_dsh_console.sh`。已有工作区可以直接打开，不必登记到仓库。可用 `COMPONENT_WORKSPACES_ROOT` 指向其他集合。升级时只替换 `web/`；迁移时先停止写入，复制整个项目目录（包括 `.agent/`），在新机器重新打开它。模型设置和会话由 DSH 单独管理。旧版 `work/dsh_web_home` 不会自动导入。

一起分发时，从父目录选择软件和需要的项目，不要直接压缩整个父目录。以下示例仅适用于已清理的系统目录；检查项目内容和日志中是否含私密信息。重新部署后重建依赖，不依赖旧机器的绝对路径。

```bash
tar --exclude=.git --exclude=.venv --exclude=node_modules --exclude=.env --exclude=__pycache__ \
    -czf bundle.tar.gz web workspaces/my-project
```

Agent runtime 的 DeepSeek Harness 迁移设计见 `docs/dsh_migration_plan.md`。

新增的多语言流水线支持 Python、C++ 和 Java 的独立候选图、多文件制品、隔离运行验证、发布与检索交付。
配置和运行说明见 [多语言实现状态](docs/multilanguage_implementation_status.md)，配置模板见
[multilanguage_pipeline.json](config/reference/multilanguage_pipeline.json)。

## 仓库内容

- `src/component_method/source_scan/`：扫描生产源码并切分代码单元。
- `src/component_method/signal_analysis/`：计算结构、重复代码和语义信号。
- `src/component_method/protocol_candidates/`：生成、压缩和冻结协议候选。
- `src/component_method/component_build/`：抽取、审核、修复和运行时验证组件。
- `src/component_method/library_publish/`：发布只读组件库和 Agent 交付包。
- `src/component_method/retrieval/`：针对后续任务检索和物化组件。
- `src/component_method/task_execution/`：运行直接基线、组件方案及正式评测。
- `src/component_method/reporting/`：汇总任务结果。
- `src/component_method/workflow/`：按上述顺序编排完整实验，不承载阶段实现。
- `config/`：公开配置模板、提示词、结构定义。
- `tests/`：组件抽取、验证和检索行为的重点测试。
- `src/component_method/workspace/`：工作区路径、历史语料和组件库发布。
- `tools/`：独立工作区准备、环境预检、清单刷新和完整性校验工具。

## 环境安装

参考运行环境为 Python 3.12：

```bash
python -m venv .venv
. .venv/bin/activate
python -m ensurepip --upgrade --default-pip
python -m pip install \
  --index-url https://download.pytorch.org/whl/cpu \
  'torch>=2.6'
python -m pip install -e '.[embeddings,test]'
```

参考环境使用 CPU-only PyTorch。不要直接用裸 `pip install` 安装全部 extras，
否则 Linux 默认软件源可能同时下载不需要的 CUDA 和 `nvidia-*` 运行库。

独立实验的 DSH 后端固定使用 Node.js 24.9.0 和 `@deepseek-ai/dsh` 0.2.2-rc.1。
在 WSL 中先加载 Linux 侧 NVM，再安装固定 lockfile 并构建受控工具：

```bash
nvm install 24.9.0
nvm use 24.9.0
cd dsh
npm ci
npm run build
cd ..
```

`command -v node` 和 `command -v npm` 应指向 WSL Linux 路径，不能位于
`/mnt/`。Agent runtime 固定使用 DSH；`AGENT_BACKEND` 省略时默认为 `dsh`，
当前内置注册项也只有 `dsh`。

业务流水线通过 `agent_runtime.create_agent_backend()` 创建 Agent，而不直接依赖
具体实现。后续增加其他 Agent 时，实现 `AgentBackend` 的 `validate_runtime()`、
`run()` 和 `runtime_identity()`，再用 `register_agent_backend()` 注册名称即可；组件
抽取、检索、任务执行、preflight 和 batch identity 不需要增加后端分支。

以下环境变量仅用于独立命令行流程；DSH Web 使用当前会话的模型设置。将 `.env.example` 复制为 Git 忽略的 `.env`，
填写接口地址和密钥后加载到当前 shell：

```bash
cp .env.example .env
# 编辑 .env，填写 OPENAI_API_BASE 和 OPENAI_API_KEY
. ./.env
```

不要提交 `.env`，也不要把真实密钥写入其他仓库文件。

以下独立实验流程需另备 `offline_artifacts/tasks/<任务>/task.json` 等离线资料，可在 `offline_artifacts/release_tasks.json` 中指定顺序。Web 工作区模式无需这些资料。

## 独立运行

先为一个任务生成可写工作区，并从对应任务镜像提取完整源码：

```bash
python tools/prepare_workspace.py \
  --task demo-task \
  --materialize-sources
python tools/preflight.py \
  --task demo-task \
  --require-model-env
```

随后可以按原子块运行：

```bash
export COMPONENT_WORKSPACES_ROOT="$(dirname "$PWD")/workspaces"
export COMPONENT_METHOD_RUN_ROOT="$COMPONENT_WORKSPACES_ROOT/default/.agent"
python -m component_method.workflow.run_stage \
  --task-root ../workspaces/default/.agent/tasks/demo-task \
  --stage prepare
python -m component_method.workflow.run_batch \
  --task demo-task \
  --blocks prepare,build,audit,publish,deliver \
  --task-workers 1 \
  --extraction-workers 1 \
  --review-workers 1
```

执行单元是六个单任务原子块（外加工作区级的 `report`），不再有九个绑定子阶段：

| 块 | 包含步骤 | 产物 |
| --- | --- | --- |
| `prepare` | 源码扫描、packet 冻结 | `inputs/focus_context_packets.json` |
| `build` | `extract → curate → prepare_reviews` | `inputs/frozen_components.json` |
| `audit` | `review → finalize_review` | `runs/<task>/review_v1/summary.json` |
| `publish` | 组件库发布 | `outputs/full_library/manifest.json` |
| `retrieval` | 检索、校验选择并物化 bundle | `attempts/<attempt>/result.json`；配置了目标时另写 `component_bundle/` |
| `task` | 运行任务 | `task_attempts/<attempt>/run_manifest.json` |
| `report` | 工作区汇总（`run_batch`） | 工作区 `summary.json` |

`deliver` 保留为兼容组合，等价于 `retrieval,task`。

用 `--blocks` 或任务配置模板 `pipeline_config.template.json` 的 `blocks` 字段选择本次要做的块，例如只抽取组件不实现任务：

```bash
python -m component_method.workflow.run_batch \
  --task demo-task --blocks prepare,build --no-report
```

只检索并实现任务（组件库已存在时）：

```bash
python -m component_method.workflow.run_batch \
  --task demo-task --blocks deliver --no-report
```

块的前置条件由 [blocks.py](src/component_method/workflow/blocks.py) 统一判断。运行前可检查：

```bash
python -m component_method.workflow.run_stage \
  --task-root ../workspaces/default/.agent/tasks/demo-task --stage build --check
```

`--check` 只读取磁盘产物并返回 `ready` / `blocked`，不会调用模型。

`prepare_workspace.py` 默认把运行输出写到系统仓库同级的 `workspaces/default/.agent/`。离线证据和冻结结果保持只读。

审核默认采用“修订后再次审核”的严格模式。若实验明确限制只能调用一次审核模型，
可在任务配置中设置 `apply_review_revisions_without_rereview=true`，`audit` 块会执行
`finalize_review` 步骤。该模式只应用审核器已经给出的完整字段替换并执行本地协议
校验，不会伪装成二次审核；发布审计状态会记录为
`revisions_applied_without_rereview`。

如果实验要求跳过审核，设置 `publish_mode` 为 `unreviewed`（或运行
`run_stage --stage publish --publish-mode unreviewed`）。该模式从 `build` 冻结的组件
直接发布，manifest 记录 `review_status: not_run`，审计文件标记为 `unreviewed`，
不会与已审核组件库混淆。

## DSH Web 控制台

首次运行需安装 uv、Node.js 24.x（最低 24.9.0）并在 `dsh/` 下执行 `npm ci && npm run build`。启动时 uv 按 `uv.lock` 自动创建或同步项目 `.venv`（Python 3.12，含多语言依赖），无需激活环境。Web 和后台抽取统一使用 `.venv/bin/python`，不会回退到系统 Python。首次同步可能需要联网。

```bash
./tools/start_dsh_console.sh --check  # 只同步和检查，不启动服务
./tools/start_dsh_console.sh          # 同步、检查并启动 Web
./tools/start_dsh_console.sh --cli    # 纯终端对话，不启动 Web
```

Docker 不可用时 `--check` 会失败；正常启动会警告，但仍可使用 Web 与离线扫描。在 DSH 中打开已有目录并新建会话。无需另建工作区配置。工作区是 DSH 注册的目录，不是终端 `cd` 后的路径。仅打开可信目录。

```text
<工作区>/
  projects/<项目>/                         共性组件抽取的源码项目
  migrations/<场景>/history/index.json      冻结迁移语料索引
  migrations/<场景>/history/examples/       含 before/after 文件角色、元数据和上下文包
  migrations/<场景>/tasks/                  待迁移任务，不作为示例
  libraries/migration/<场景>/               审核发布后的迁移组件库
  .agent/migration/<场景>/runs/              扫描和抽取记录
  .agent/tasks/<任务>/outputs/full_library/ 共性组件库
```

### 从源码抽取共性组件

直接在 DSH 打开源码仓库（如 `flask/`）并新建会话，无需创建 `projects/`。在「设置 → 模型」保存官方 DeepSeek 的 API 密钥，或添加 OpenAI Chat Completions 兼容提供商并保存地址、密钥和模型。再在**当前会话**中选择模型。共性组件抽取、迁移组件抽取和项目迁移在提交时读取该选择，无需在 `.env` 重复配置。官方 DeepSeek 的后台任务使用同一模型和 API 密钥访问官方 Chat Completions 接口；不使用 DeepSeek 账号登录令牌。自定义代理请使用单独的兼容提供商。

对话示例：“扫描当前仓库，只扫描不抽取。” 确认候选数量后输入：“对工作仓库提取共性组件。” 直接打开仓库时省略 `project` 或使用仓库目录名，`.agent/` 位于仓库根目录，扫描排除该目录。建议将 `.agent/` 加入本地 Git 忽略规则，避免提交源码快照和运行记录。

多项目模式仍可将源码放在 `projects/demo/`，在 DSH 打开包含 `projects/` 的上一级目录。无需准备 `offline_artifacts`、任务配置、向量或迁移示例。在对话框中输入：

- “扫描 demo 的 Python 源码，列出共性组件候选，不调用抽取模型。”（`component_extract`，`scan_only=true`）
- “从 demo 抽取共性组件，审核验证后发布，告诉我发布数量和库路径。”（`component_extract`）

默认按已安装的语言后端自动识别仓库中的 Python、C/C++ 和 Java 源码，混合仓库同时扫描多种语言。启动脚本自动安装 `multilanguage` 解析依赖。仅在限定范围时传 `languages`，例如 `["cpp", "java"]`。扫描按语言分别用代码克隆、语法结构和协议关系召回跨文件候选，不使用实验版语义向量。单文件或相似性不足会返回 `no_candidates`，不调用抽取模型。

完整抽取需要上述 Node.js 24.x 环境、已构建的 DSH 插件、Docker 和上述 DSH 会话模型配置。无需指定语言、镜像或并发参数。只扫描不启动 Docker。完整抽取依据候选包选择验证镜像：纯 Python 使用通用工具镜像；有 C/C++ 或 Java 包时，首次自动构建共享工具链镜像，后续按基础镜像 ID 和构建配方复用。首次构建需要联网访问镜像源和 Debian 软件源，构建上下文不包含项目源码。工具链检查通过后才启动抽取 Agent。`inputs/runtime.json` 记录本次镜像 ID、语言和构建文件。Docker 部署时，工作区必须在宿主机和容器内以相同绝对路径可写挂载。

每次运行创建独立的 `.agent/tasks/source-<项目>-<随机标识>/`，扫描和模型使用筛选后的源码快照，不修改原项目。可用 DSH 的 `job_output` 查看任务结果。仅审核和运行验证通过的组件出现在“组件中心”面板，重复运行不会覆盖旧库。

完整抽取会重新读取源码以核对摘要。如果项目、语言列表、源码摘要和扫描版本匹配，且候选与上下文包文件通过摘要检查，则复用已完成的只扫描任务，跳过 AST、克隆分析和候选召回。`reused_scan` 指向原扫描任务；旧版无校验信息的任务不会命中。显式“只扫描”会重新生成候选。

直接启动 `./tools/start_dsh_console.sh --port 3081` 即可。每个共性组件抽取任务默认同时处理 3 个包，组件 Agent、依赖准备和烟测默认共享 3 个执行槽。只有调整限额时才需要设置 `COMPONENT_PACKET_WORKERS` 和 `COMPONENT_MAX_ACTIVE_AGENTS`（正整数）。文件锁位于 `~/.cache/component-method/slots`，共享主目录的进程应使用相同的全局限额。展开后台任务可查看排队、抽取、审核和验证进度。

默认 Python 镜像无需按仓库重建。对于根目录含 `pyproject.toml` 和 `uv.lock` 的单项目仓库，完整抽取在模型调用前用 `uv` 离线校验并导出运行依赖，不包含开发组。首次准备依赖时，隔离的安装容器会请求公开 PyPI，仅安装锁定且带哈希的 wheel，不挂载源码。安装结果按镜像 ID 和依赖清单缓存在 `~/.cache/component-method/python-deps`，烟测只读挂载，仍然断网。仅扫描时不准备依赖。没有这对文件时，可使用每行精确锁定版本和 SHA256 的 `requirements.txt`，不会自动安装未锁定依赖。

C/C++ 使用 C++ 后端，保留根目录 `compile_commands.json` 中支持的编译参数和仓库内头文件路径。Java 自动挂载仓库根目录 `lib/`、`libs/` 中的本地 JAR。工具会识别常见构建文件，但不会执行仓库的构建脚本或自动下载 Maven、Gradle、Conan、vcpkg 依赖。需要额外系统库、私有依赖或指定工具链时，管理员可用 `COMPONENT_MULTILANGUAGE_IMAGE` 覆盖自动选择；自定义镜像需自带 Python 驱动环境及相应依赖。

### 跨工作区共享已发布组件库

“组件中心”面板可筛选全部来源、当前工作区或共享组件库。默认不共享任何私有项目。需要共享时，在系统仓库根目录使用与服务一致的 `COMPONENT_WORKSPACES_ROOT`，手动发布已经审核的版本（不是 `.agent/tasks` 下的临时产物）：

```bash
PYTHONPATH=src .venv/bin/python -m component_method.workspace.shared publish ../workspaces/A migration cuda_to_musa
PYTHONPATH=src .venv/bin/python -m component_method.workspace.shared publish ../workspaces/A general demo
PYTHONPATH=src .venv/bin/python -m component_method.workspace.shared import ../workspaces/B general demo
```

`publish` 将当前库的整个版本复制到工作区集合的 `_shared/libraries/<类型>/<名称>/`，所有连接该集合的工作区均可查看。发布前检查库中的代码、来源和说明是否适合共享。`import` 将共享版本复制为目标工作区同名库的新当前版本。两种操作均保留旧版本。实际迁移优先复用同场景本地库，没有时自动复用共享库，续跑使用启动时保存的副本。共享库不是迁移前后对照，不能代替抽取所需的案例。

### 从历史示例抽取迁移组件

“提取共性组件”从源码抽取；“提取 demo 的迁移组件”从迁移案例抽取。缺少案例时停止并提示补充，不会先试共性组件抽取或自动执行项目迁移。

同一案例可以包含 C/C++、Python 和 Java。`.pyi` 按 Python 处理，未知 stub 保留文件级证据。源码优先读取 UTF-8，失败后尝试 GB18030（含 GBK）；普通扫描和迁移示例使用 UTF-8 快照。项目迁移只转换工作副本中识别到的源码和构建文件，同路径文件发布时恢复原编码。DSH Web 对常用源码类型提供 8 MiB 以内的 GBK 读取兼容，不改变通用编辑工具的写入规则。


在 `migrations/demo/examples/<示例名>/before/` 和 `after/` 放置改动前后的文本源码，或在 `migrations/demo/history/` 提供带 `policy.library_source_repos` 的冻结语料。只有 `spec.yaml` 不等于已有冻结语料。待迁移任务放在 `tasks/`，不会参与抽取。

在 DSH 中先用 `component_workspace_inspect` 检查项目，再用 `migration_extract` 指定场景 `demo`、`scan_only=true` 离线检查。若两种来源都存在，明确选择 `source=examples` 或 `source=history`。完整抽取需要会话模型和运行环境。发布版本指针相对于当前组件库解析。

**自动维护与手动抽取不同。** 普通迁移通过任务配置的验证后，后台只抽取本次收录的案例。新组件通过审核后，与该场景当前本地库合并；没有本地库时，沿用本次迁移固定的共享库副本（如有）。同一来源案例不会重复加入，不同案例的同名组件保留独立 ID。只有新版本校验通过才切换 `current.json`，原版本不变。可在 `.agent/tasks/<run_id>/maintenance.json` 查看维护结果。手动 `migration_extract` 仍从所选来源独立建库，不自动合并其他来源。验证范围取决于任务的验证命令，静态检查通过不代表数值等价。

### 迁移任务和复验

**CodeMeepo（可选）**：按 [DSH 配置和使用示例](docs/codemeepo_pilot.md#dsh-web-和终端) 登记 Python 项目的迁移目标与独立 Oracle 后，可在 Web 对话中明确要求 CodeMeepo 迁移，或在终端使用 `/codemeepo run 场景 项目 配置名`。该模式固定使用 Docker，全量验证和结构审计均通过后才发布，不自动启动组件库维护。下述默认宿主策略仅适用于原有模式。

`migration_run` 直接迁移当前仓库或 `projects/` 下的项目时，默认在运行 DSH Web 的环境中执行，不再启动单独的迁移容器。Web 本身若在容器中，宿主环境就是该容器。迁移在源码副本中执行，验证使用新的副本。项目根目录已有 `.venv/bin/python` 时优先使用该虚拟环境，否则使用服务启动时的 `PATH`。请提前安装项目的运行和测试依赖；不会自动安装依赖或继承交互式 shell 的全部环境变量。

**宿主模式仅用于可信仓库。** 请用非 root 用户和用户组运行服务。起始工作目录检查和环境变量过滤不构成沙箱，命令仍能访问该用户有权限的文件和网络。启动服务前设置 `COMPONENT_MIGRATION_BACKEND=docker` 可改用 Docker；仅设置 `COMPONENT_MIGRATION_IMAGE` 也会选用 Docker。显式指定 `COMPONENT_MIGRATION_BACKEND=host` 可让直接迁移使用宿主模式。

`migration_validate` 根据 `run_id` 在副本中复验，默认沿用原执行方式，指定 `image` 时改用 Docker，不调用模型。旧运行记录仍按 Docker 复验。结果位于 `results/migrations/<场景>/<任务>/<run_id>/`，报告位于 `reports/migrations/<场景>/<任务>/<run_id>/`。复验前不要直接在结果目录运行测试或修改文件。

预定义的旧式任务继续使用 Docker。在 `migrations/demo/tasks/one/source/` 放置源码，在同级 `task.json` 配置：

```json
{"instructions":"将旧接口替换为新接口", "image":"my-toolchain:local", "validate":"python -m unittest"}
```

镜像须在本机存在，支持 `sleep`、Bash 和验证工具。此验证只执行指定命令，不等价于旧实验的隐藏评测。旧 `task.yaml` 不会被自动执行；不要把答案、隐藏测试或密钥放入 `source/`。

项目附带一个 DSH Web 插件 `dsh/plugins/component-method-console`。它不 fork
DSH 前端，而是在 `dsh web` 的左侧栏增加一个 **“组件中心”** 全局入口：

- 点击后主内容区切换为中文的组件中心；
- 展示当前会话工作区的共性组件和迁移组件；
- 支持按任务分组、搜索、能力过滤和组件详情；
- 不再使用旧的 `CM` 按钮或右侧栏 `Pipeline` 页签；
- 保留 `component_run_stage` / `component_check_submission` 工具卡片、
  turn-tail 结果卡和设置页运行时信息。

无模型验收：

```bash
.venv/bin/python tools/verify_dsh_console.py
```

详细说明见 `dsh/plugins/component-method-console/README.md`。

## Docker 运行

### 双架构离线包（模型走 API）

联网构建机需要 Git、Docker Buildx 和能运行 `linux/amd64`、`linux/arm64` 的 Docker 引擎（非本机架构需配置模拟器）。在仓库根目录执行 `./tools/build_offline.sh`，两套镜像都通过断网检查后，拿到 `dist/component-method-offline-时间戳-linux-amd64-arm64.tar.gz`。

将一个压缩包复制到目标 Linux 机器（只需本机 Docker，不需要 Buildx 或源码），在空目录运行：

```bash
tar -xzf component-method-offline-*-linux-amd64-arm64.tar.gz
cd component-method-offline
./start.sh        # 默认 Web，也可显式使用 ./start.sh --web
# 或者在无浏览器的机器上运行：
./start.sh --cli  # 前台终端对话，不启动 Web，不绑定端口
```

启动脚本根据 Docker 引擎架构只加载对应镜像。两种模式共用 `workspaces/` 和同一容器名，一次只运行一种。用户项目额外依赖需自备。容器可访问 Docker socket，仅用于可信项目。

**Web 模式**：打开日志里的登录链接，在「设置 → 模型」配置可访问的 API。`Ctrl+C` 只退出日志，用 `docker stop component-method-offline` 停止服务，再切换到终端模式。

**终端模式**：将项目目录放到 `workspaces/` 下，例如 `workspaces/demo/`，然后在交互式终端启动 `./start.sh --cli`。默认工作区是 `default`。示例输入：

```text
/workspace demo
/inspect
请只扫描当前仓库的公共组件候选，不要抽取。
```

`/workspace` 列出目录，`/inspect` 本地查看项目、迁移场景和已发布的组件库，均不需要模型。首次自然语言对话会提示补全支持工具调用的 OpenAI 兼容 Chat Completions API 地址（例如 `https://example.org/v1`）、模型名和密钥。也可在启动前导出 `OPENAI_API_BASE`、`MODEL_NAME`、`OPENAI_API_KEY`。容器内的 `localhost` 指容器自身。终端不读取 Web 会话凭据；交互输入的密钥不回显、不写入配置文件。用 `/model` 重新配置。

对话可调用与 Web 相同的工作区检查、共性组件抽取、迁移组件抽取、迁移和复验工具。检查以外的任务会显示参数，输入 `y` 确认后在前台执行，直接回车取消。对话、工作区信息和工具结果会发送给所选模型，请先确认数据可以提供给该 API。`/new`、切换工作区或重新配置模型会清空对话。`/exit` 退出并停止容器，工作区和 `.dsh-home/` 保留。

### 开发模式

仓库提供 `docker/` 运行镜像和 `tools/docker_*.sh` 启动脚本。默认方式是
**单应用容器 + 宿主机 Docker socket + 仓库同路径 bind mount**：

```bash
./tools/docker_up.sh -d
docker logs component-method-console 2>&1 | grep 'dsh web:'
```

打开日志里的完整 token URL。验收：

```bash
./tools/docker_smoke.sh
```

完整说明见 [Docker 运行](docs/docker_deployment.md)。

## 系统测试

```bash
python -m pytest
COMPONENT_DSH_PYTHON_BIN="$PWD/.venv/bin/python" node --test dsh/plugins/component-method-console/test/*.test.mjs
```
