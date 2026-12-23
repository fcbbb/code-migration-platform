"""Explicit versioned sharing. Never enumerate peer workspaces or their tasks."""
import argparse
from pathlib import Path
import shutil
from uuid import uuid4

from component_method.workflow.json_io import load_json, write_json
from . import WorkspaceContext, workspace_home
from .libraries import activate, regular_files


def shared_store(*, create=False):
    root = workspace_home() / '_shared'
    if root.is_symlink():
        raise ValueError('共享库目录不能是符号链接')
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return WorkspaceContext(root) if root.is_dir() else None


def shared_version(kind, name, version=None):
    store = shared_store()
    if not store:
        return None
    base = ('libraries', kind, name)
    if not version:
        pointer = store.path(*base, 'current.json')
        if not pointer.is_file():
            return None
        version = load_json(pointer)['version']
    library = store.path(*base, 'versions', version)
    manifest = store.path(*base, 'versions', version, 'manifest.json')
    if not load_json(manifest).get('components'):
        raise ValueError('共享库为空')
    return library


def transfer(ws, kind, name, *, publish):
    if kind not in ('general', 'migration'):
        raise ValueError('未知组件库类型')
    if ws.root == workspace_home() / '_shared':
        raise ValueError('请选择普通工作区')
    base = ('libraries', kind, name)
    if publish:
        pointer = ws.path(*base, 'current.json')
        version = load_json(pointer)['version'] if pointer.is_file() else None
        source = ws.path(*base, 'versions', version) if version else ws.path(*base)
        origin = {'workspace': ws.root.name, 'version': version or 'legacy'}
    else:
        source = shared_version(kind, name)
        if not source:
            raise ValueError('没有该共享组件库')
        origin = {'workspace': '_shared', 'version': source.name}
    files = [file for file in regular_files(source)
             if file.relative_to(source).parts[0] not in ('versions', 'current.json')]
    if not load_json(source / 'manifest.json').get('components'):
        raise ValueError('不能共享空组件库')
    if kind == 'migration':
        from component_method.component_build.methodology.publish import verify_library
        verify_library(source)
    # Publish only after every file has been copied. Previous versions stay pinned.
    target = shared_store(create=True) if publish else ws
    dest = target.path(*base, 'versions', uuid4().hex)
    dest.mkdir(parents=True)
    for file in files:
        path = dest / file.relative_to(source)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, path)
    write_json(dest / 'share-origin.json', origin)
    activate(dest.parent.parent, dest.name)
    return dest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='将已发布的组件库共享给全部工作区，或导入并激活共享版本')
    parser.add_argument('action', choices=('publish', 'import'))
    parser.add_argument('workspace', type=Path)
    parser.add_argument('kind', choices=('general', 'migration'))
    parser.add_argument('name')
    args = parser.parse_args()
    print(transfer(WorkspaceContext(args.workspace), args.kind, args.name, publish=args.action == 'publish'))
