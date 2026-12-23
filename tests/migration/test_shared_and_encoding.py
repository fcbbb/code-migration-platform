import pytest

from component_method.workflow.json_io import write_json
from component_method.workflow.workspace_extract import scan
from component_method.workspace import WorkspaceContext, migration
from component_method.workspace.corpus import knowledge
from component_method.workspace.history import prepare_history
from component_method.workspace.libraries import activate
from component_method.workspace.shared import shared_version, transfer


def test_shared_general_library_requires_publication(tmp_path, monkeypatch):
    monkeypatch.setenv('COMPONENT_WORKSPACES_ROOT', str(tmp_path))
    base = tmp_path / 'a/libraries/general/demo'
    source = base / 'versions/v1'
    write_json(source / 'manifest.json', {'components': [{'bundle_id': 'test'}]})
    activate(base, 'v1')
    (tmp_path / 'b').mkdir()
    assert shared_version('general', 'demo') is None
    a, b = (WorkspaceContext(tmp_path / key) for key in ('a', 'b'))
    published = transfer(a, 'general', 'demo', publish=True)
    assert shared_version('general', 'demo') == published
    imported = transfer(b, 'general', 'demo', publish=False)
    assert (imported / 'manifest.json').read_bytes() == (source / 'manifest.json').read_bytes()
    (source / 'link').symlink_to(tmp_path)
    with pytest.raises(ValueError):
        transfer(a, 'general', 'demo', publish=True)
    assert shared_version('general', 'demo') == published


def test_local_precedes_shared_and_shared_run_is_pinned(tmp_path, monkeypatch):
    monkeypatch.setenv('COMPONENT_WORKSPACES_ROOT', str(tmp_path))
    base = tmp_path / '_shared/libraries/migration/demo'
    manifest = {'components': [{'bundle_id': 'shared'}]}
    write_json(base / 'versions/v1/manifest.json', manifest)
    activate(base, 'v1')
    root = tmp_path / 'b'
    root.mkdir()
    ws = WorkspaceContext(root)
    library, version, cases = knowledge(ws, 'demo', None, root / 'run')
    assert version == 'v1' and not cases
    activate(base, 'v2')
    assert (library / 'manifest.json').is_file()
    local = root / 'libraries/migration/demo'
    write_json(local / 'manifest.json', manifest)
    assert knowledge(ws, 'demo', None, root / 'other')[0] == local


def test_gbk_scan_and_history_are_utf8_snapshots(tmp_path):
    ws = WorkspaceContext(tmp_path)
    for i, role in enumerate(('before', 'after')):
        folder = tmp_path / 'migrations/demo/examples/case' / role
        folder.mkdir(parents=True)
        (folder / 'app.py').write_bytes(f'# 中文注释\ndef f(): return {i}\n'.encode('gbk'))
    task = tmp_path / 'task'
    task.mkdir()
    scan(folder, task, ['python'])
    history = prepare_history(ws, 'demo', 'examples', tmp_path / 'run')
    for repo in (task / 'repository', history / 'examples/case/repo/after'):
        assert '中文注释' in (repo / 'app.py').read_text(encoding='utf8')
    assert '中文注释' in (folder / 'app.py').read_bytes().decode('gbk')


def test_gbk_migration_round_trip(tmp_path, monkeypatch):
    source = tmp_path / 'projects/p'
    source.mkdir(parents=True)
    original = '// 中文\r\nint a = 1;\r\n'.encode('gbk')
    (source / 'main.cpp').write_bytes(original)
    def agent(run, library, spec):
        path = run / 'source/main.cpp'
        assert '中文' in path.read_bytes().decode('utf8')
        path.write_bytes(path.read_bytes().replace(b'1', b'2'))
    monkeypatch.setattr(migration, '_agent', agent)
    result = migration.execute(WorkspaceContext(tmp_path), 'demo', 'p', project='p', skip_validation=True)
    assert (source / 'main.cpp').read_bytes() == original
    assert (tmp_path / result['result'] / 'main.cpp').read_bytes() == original.replace(b'1', b'2')
