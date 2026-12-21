"""Migrate a source snapshot, then validate a fresh copy without model access."""
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4

import docker

from component_method.agent_runtime.contracts import AgentRunRequest
from component_method.agent_runtime.dsh_headless import DshHeadlessBackend
from component_method.agent_runtime.status import SUBMITTED
from component_method.component_build.contracts import RepositoryContext
from component_method.component_build.validation.execution import execute_invocation
from component_method.languages.contracts import RuntimeInvocation
from component_method.workflow.json_io import load_json, write_json
from .libraries import regular_files


def _copy(source: Path, dest: Path):
    files = list(regular_files(source))
    if not files:
        raise ValueError(f'缺少迁移源码：{source}')
    dest.mkdir(parents=True)
    for file in files:
        target = dest / file.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(file, target)


def _agent(run: Path, library: Path, spec: dict):
    backend = DshHeadlessBackend(api_key=os.environ['OPENAI_API_KEY'], base_url=os.environ['OPENAI_API_BASE'])
    backend.validate_runtime()
    client = docker.from_env()
    try:
        image = client.images.get(spec['image']).id
        container = client.containers.run(
            image, ['sleep', '1800'], entrypoint=[], detach=True, working_dir='/workspace',
            volumes={str(run / 'source'): {'bind': '/workspace', 'mode': 'rw'},
                     str(library): {'bind': '/library', 'mode': 'ro'}},
            user=f'{os.getuid()}:{os.getgid()}', network_mode='none', read_only=True,
            cap_drop=['ALL'], security_opt=['no-new-privileges:true'], tmpfs={'/tmp': 'size=256m'},
            pids_limit=256, mem_limit='2g')
        try:
            result = backend.run(AgentRunRequest(
                run_id=run.name, role='task', model=os.environ['MODEL_NAME'], profile_name='component-method-task',
                system_prompt='Use controlled_bash to read /library/manifest.json and relevant migration components. '
                              'Edit only /workspace. Summarize changes when finished.',
                task_prompt=spec['instructions'], output_dir=run / 'agent', container_name=container.name,
                container_cwd='/workspace', command_timeout_seconds=120, total_timeout_seconds=1500,
                step_limit=None, submission_mode='none', submission_role=None))
            if result.status != SUBMITTED:
                raise RuntimeError(f'迁移未完成：{result.status}')
            return image
        finally:
            container.remove(force=True)
    finally:
        client.close()


def execute(ws, scenario: str, task: str, version: str | None):
    task_parts = ('migrations', scenario, 'tasks', task)
    config = ws.path(*task_parts, 'task.json')
    if not config.is_file():
        raise ValueError('请提供 task.json 和 source/，旧版实验任务需先准备独立源码和验证配置')
    spec = load_json(config)
    if not all(isinstance(spec.get(k), str) and spec[k].strip() for k in ('instructions', 'image', 'validate')):
        raise ValueError('task.json 必须提供 instructions、image、validate')
    if not version:
        raise ValueError('缺少迁移库版本')
    parts = ('libraries', 'migration', scenario)
    if version != 'legacy':
        parts += ('versions', version)
    if not load_json(ws.path(*parts, 'manifest.json')).get('components'):
        raise ValueError('迁移组件库为空')
    run_id = uuid4().hex
    run = ws.path('reports', 'migrations', scenario, task, run_id)
    run.mkdir(parents=True)
    _copy(ws.path(*task_parts, 'source'), run / 'source')
    image = _agent(run, ws.path(*parts), spec)
    write_json(run / 'run.json', {'image': image, 'validate': spec['validate'], 'version': version})
    return validate(ws, scenario, task, run_id)


def validate(ws, scenario: str, task: str, run_id: str):
    if not re.fullmatch('[a-f0-9]{32}', run_id):
        raise ValueError('无效运行 ID')
    parts = ('reports', 'migrations', scenario, task, run_id)
    spec = load_json(ws.path(*parts, 'run.json'))
    source = ws.path(*parts, 'source')
    check = ws.path(*parts, 'checks', uuid4().hex)
    _copy(source, check / 'build')
    for name in ('artifact', 'driver', 'smoke'):
        (check / name).mkdir()
    invocation = RuntimeInvocation(('sh', '-ec', spec['validate']), '/work', timeout_seconds=300)
    result, runtime = execute_invocation(invocation, check, RepositoryContext(source, runtime_image=spec['image']))
    report = {'run_id': run_id, 'check_id': check.name, 'version': spec['version'],
              'status': 'passed' if not result.returncode and not result.timed_out else 'failed'}
    write_json(check / 'report.json', {**report, 'runtime': runtime, 'process': result.to_json()})
    return report
