"""Workspace-local migration knowledge. Only publish a complete, checked pair."""
import hashlib
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from component_method.workflow.json_io import load_json, write_json
from .libraries import regular_files


def digest(root):
    hashes = {}
    for file in regular_files(root):
        h = hashlib.sha256()
        with file.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                h.update(block)
        hashes[file.relative_to(root).as_posix()] = h.hexdigest()
    return hashes


def _copy_pair(source: Path, dest: Path):
    for role in ('before', 'after'):
        folder = source / role
        for item in regular_files(folder):
            target = dest / role / item.relative_to(folder)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(item, target)


def verified(path):
    evidence = path / 'validation.json'
    return (not path.is_symlink() and not evidence.is_symlink() and evidence.is_file()
            and load_json(evidence).get('status') == 'passed')


def knowledge(ws, scenario, version, run):
    base = ('libraries', 'migration', scenario)
    pointer = ws.path(*base, 'current.json')
    if not version and pointer.is_file():
        version = load_json(pointer)['version']
    if not version and ws.path(*base, 'manifest.json').is_file():
        version = 'legacy'
    if version:
        parts = base if version == 'legacy' else (*base, 'versions', version)
        if load_json(ws.path(*parts, 'manifest.json')).get('components'):
            return ws.path(*parts), version, []
    if not version:
        from .shared import shared_version
        shared = shared_version('migration', scenario)
        if shared:
            # Pin a relocatable snapshot, including for interrupted batch runs.
            snapshot = run / 'shared-library'
            for file in regular_files(shared):
                dest = snapshot / file.relative_to(shared)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, dest)
            return snapshot, shared.name, []
    cases = []
    for kind, root in (
        ('corpus', ws.path('.agent', 'corpus', 'migrations', scenario)),
        ('examples', ws.path('migrations', scenario, 'examples')),
        ('history', ws.path('migrations', scenario, 'history', 'examples')),
    ):
        if not root.is_dir():
            continue
        for case in sorted(root.iterdir()):
            if case.name.startswith('.') or case.is_symlink() or not case.is_dir():
                continue
            if kind == 'corpus' and not verified(case):
                continue
            source = case / 'repo' if kind == 'history' else case
            if source.is_symlink() or not all((source / key).is_dir() for key in ('before', 'after')):
                continue
            name = f'{kind}-{case.name}'
            _copy_pair(source, run / 'examples' / name)
            cases.append(name)
            if len(cases) == 3:
                return None, None, cases
    return None, None, cases


def record_case(ws, spec, evidence, snapshot):
    if evidence['status'] != 'passed':
        return
    scenario, run_id = spec['scenario'], spec['run_id']
    dest = ws.path('.agent', 'corpus', 'migrations', scenario, run_id)
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent, prefix='.record-') as tmp:
        staged = Path(tmp) / 'pair'
        for role, root in [('before', ws.path('.agent', 'tasks', run_id, 'before')),
                           ('after', ws.path('results', 'migrations', scenario, spec['task'], run_id))]:
            for item in regular_files(root):
                target = staged / role / item.relative_to(root)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(item, target)
            if digest(staged / role) != snapshot[role]:
                raise ValueError('快照或迁移结果已变化，未收录案例')
        write_json(staged / 'validation.json', evidence)
        write_json(staged / 'metadata.json', spec)
        staged.rename(dest)
