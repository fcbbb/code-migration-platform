"""Publish immutable library versions with relocatable, atomic pointers."""
import json
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile

from component_method.workflow.json_io import load_json
from . import WorkspaceContext


def regular_files(root: Path):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f'需要普通目录：{root}')
    for path in sorted(root.rglob('*')):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f'不支持链接或特殊文件：{path}')
        if path.is_file():
            yield path


def activate(root: Path, version: str) -> None:
    with NamedTemporaryFile('w', dir=root, delete=False, encoding='utf-8') as stream:
        json.dump({'version': version}, stream)
    Path(stream.name).replace(root / 'current.json')


def publish_general(workspace: WorkspaceContext, project: str, task: Path) -> Path:
    source = workspace.path('.agent', 'tasks', task.name, 'outputs', 'full_library')
    if task.parent != workspace.tasks:
        raise ValueError('任务不属于当前工作区')
    files = list(regular_files(source))
    if not load_json(source / 'manifest.json').get('components'):
        raise ValueError('不能发布空组件库')
    target = workspace.path('libraries', 'general', project, 'versions', task.name)
    target.mkdir(parents=True)
    for path in files:
        dest = target / path.relative_to(source)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    activate(target.parent.parent, task.name)
    return target
