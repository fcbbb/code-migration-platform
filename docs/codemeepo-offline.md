# CodeMeepo 离线双版本对照

在仓库根目录、非 root 用户、已安装项目依赖及已有本地 Python Docker 镜像的环境中执行。只传入可信代码目录：两个控制器均在主机进程中运行。脚本替换固定计划的 Translator，不配置模型、不调用 DSH；保留各版本真实 `run_pilot`、构建、单测、Docker CLI Oracle、重试与最终复验。

```bash
work=$(mktemp -d)
git archive e648d09 src | tar -x -C "$work"
.venv/bin/python -IB tools/codemeepo_offline.py \
  --baseline "$work" --candidate "$PWD" --output "$work/results" \
  --image "$(docker image inspect python:3.12-slim --format '{{.Id}}')"
```

同一套 till 样例从 CLI 经 checkout、Cart 到 pricing。固定外部预期检查零数量、累计状态、历史收据保留、异常发生前已提交的写入和负数拒绝。轻量单测刻意只检查单次加入；因此状态与写入错误必须由 Oracle 捕获。

- `success`：等价改写，首次与最终门禁均通过。
- `repair`：丢失累计状态，只允许收到 state 失败反馈后修正，再通过最终复验。
- `blocked`：错误地覆盖原收据，两种输入均不匹配，单次预算用尽后必须失败。

输出目录必须不存在。查看 `comparison.json` 的控制器文件摘要、镜像、逐场景结果和差异，以及 `baseline`、`candidate` 下独立的运行报告。任一版本未命中预期序列时返回非零；基础设施异常也会中断，不能算成功阻断。`passed` 表示两版行为均符合脚本预期，不代表真实模型自主迁移、正式交付或性能提升。
