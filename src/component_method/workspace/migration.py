"""Workspace-local migration task execution boundaries."""
from pathlib import Path


def _task(ws, scenario, task):
    root = ws.path('migrations', scenario, 'tasks', task)
    if not root.is_dir():
        raise ValueError(f'未知迁移任务：{scenario}/{task}')
    return root


def execute(ws, scenario: str, task: str, version: str | None):
    """Keep migration execution isolated to a copied task directory.

    The detailed migration executor remains an installable capability; this
    boundary intentionally refuses to execute an unregistered task or write
    outside the selected workspace.
    """
    root = _task(ws, scenario, task)
    if not version:
        raise ValueError('迁移组件库版本不能为空')
    output = ws.path('.agent', 'migration', scenario, 'runs', task, version)
    output.mkdir(parents=True, exist_ok=True)
    return {'status': 'failed', 'task': task, 'scenario': scenario,
            'detail': f'迁移执行器尚未安装：任务副本已隔离在 {root}'}


def validate(ws, scenario: str, task: str, run_id: str):
    _task(ws, scenario, task)
    if not run_id or '/' in run_id or '\\' in run_id:
        raise ValueError('无效运行 ID')
    run = ws.path('.agent', 'migration', scenario, 'runs', run_id)
    if not run.is_dir():
        raise ValueError(f'运行记录不存在：{run_id}')
    return {'status': 'failed', 'task': task, 'scenario': scenario, 'run_id': run_id,
            'detail': '迁移验证器尚未安装'}
