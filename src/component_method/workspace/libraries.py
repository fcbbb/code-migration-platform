"""Publish immutable library versions with relocatable, atomic pointers."""
import json
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock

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
    # Manual publication/import must not move the pointer between an automatic
    # maintainer's read of the current version and its final atomic switch.
    if root.parent.name == 'migration':
        with FileLock(str(root / 'versions' / '.activate.lock')):
            _replace_current(root, version)
    else:
        _replace_current(root, version)


def activate_increment(ws: WorkspaceContext, scenario: str, version: str, addition: Path,
                       *, shared_snapshot: Path | None = None) -> dict:
    from component_method.component_build.methodology.publish import (
        merge_libraries,
        verify_library,
    )

    parts = ('libraries', 'migration', scenario)
    target = ws.path(*parts, 'versions', version)
    target.parent.mkdir(parents=True, exist_ok=True)
    root = target.parent.parent
    with FileLock(str(ws.path(*parts, 'versions', '.activate.lock'))):
        pointer = ws.path(*parts, 'current.json')
        if pointer.is_file():
            base = ws.path(*parts, 'versions', load_json(pointer)['version'])
        elif ws.path(*parts, 'manifest.json').is_file():
            base = root  # unversioned local library
        else:
            base = shared_snapshot
        if base is None:
            shutil.copytree(addition, target)
            result = verify_library(target)
        else:
            result = merge_libraries(base, addition, target)
        if not result['component_count']:
            raise RuntimeError('增量发布为空，保留旧版本')
        # Compare with the actual locked base, not the version a task started with.
        previous = set() if base is None else {
            item['bundle_id'] for item in load_json(base / 'manifest.json')['components']
        }
        result['added_ids'] = [key for key in result['bundle_ids'] if key not in previous]
        _replace_current(root, version)
        return result


def _replace_current(root: Path, version: str) -> None:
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
