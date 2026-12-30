"""Exercise the real workspace/publisher with recorded responses, not a model."""
import shutil

import pytest

from component_method.component_build.methodology import pipeline
from component_method.component_build.methodology.publish import verify_library
from component_method.workflow import workspace_migration as flow
from component_method.workflow.json_io import load_json, write_json
from component_method.workspace import WorkspaceContext
from component_method.workspace.corpus import digest, knowledge
from component_method.workspace.libraries import activate_increment


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv('COMPONENT_WORKSPACES_ROOT', str(tmp_path))
    root = tmp_path / 'ws'
    root.mkdir()
    fixtures = tmp_path / 'fixtures'
    monkeypatch.setattr(pipeline, 'make_runner', lambda args: pipeline.FixtureRunner(fixtures))
    return WorkspaceContext(root)


def example(ws, case, title, *, initial=False, verdict='publish'):
    if initial:
        path = ws.path('migrations', 'demo', 'examples', case)
    else:
        path = ws.path('.agent', 'corpus', 'migrations', 'demo', case)
        write_json(path / 'validation.json', {'status': 'passed'})
    for i, role in enumerate(('before', 'after')):
        (path / role).mkdir(parents=True)
        (path / role / 'main.py').write_text(f'def read(): return {i}\n')
    fixtures = ws.root.parent / 'fixtures'
    write_json(fixtures / 'methodology' / f'{case}.json', {'transformations': [{
        'title': title,
        'when_to_use': 'Porting file access behind an existing handle abstraction.',
        'mapping_rules': ['Use a descriptor instead of a file handle.'],
        'semantic_deltas': ['Report errors through errno.'],
        'pitfalls': ['Short reads can be normal.'],
        'procedure': ['Inspect callers and preserve the contract.'],
        'verification': ['Test opening, reading and closing files.'],
        'boundary': 'Local file operations only, not asynchronous I/O.',
    }]})
    key = title.lower().replace(' ', '-')
    write_json(fixtures / 'methodology_review' / f'{key}.json', {
        'transformation_id': key, 'verdict': verdict, 'must_change': [],
        'summary': 'The mapping has a well-defined scope and verification steps.',
    })


def current(ws):
    folder = ws.path('libraries', 'migration', 'demo')
    return folder / 'versions' / load_json(folder / 'current.json')['version']


def test_manual_progress_tracks_scan_publication_and_failure(workspace, monkeypatch):
    ws = workspace
    example(ws, 'seed', 'File lifecycle', initial=True)
    runs = ws.path('.agent', 'migration', 'demo', 'runs')
    scan = flow.extract(ws, 'demo', 'examples', True)
    assert load_json(runs / scan['run_id'] / 'progress.json')['status'] == 'scanned'
    result = flow.extract(ws, 'demo', 'examples', False)
    published = load_json(runs / result['run_id'] / 'progress.json')
    assert published['status'] == 'published' and published['published_count'] == 1

    def fail(args):
        assert any(load_json(p)['status'] == 'running' for p in runs.glob('*/progress.json'))
        raise RuntimeError('review unavailable')

    monkeypatch.setattr(pipeline, 'run', fail)
    with pytest.raises(RuntimeError, match='review unavailable'):
        flow.extract(ws, 'demo', 'examples', False)
    assert sorted(load_json(p)['status'] for p in runs.glob('*/progress.json')) == ['failed', 'published', 'scanned']
    assert current(ws).name == result['run_id']


def test_maintenance_extends_published_library_without_reextracting_prior_cases(workspace):
    ws = workspace
    for i in range(3):
        example(ws, f'seed{i}', f'File lifecycle {i}', initial=True)
    flow.extract(ws, 'demo', 'examples', False)
    original = current(ws)
    old_hashes = digest(original)
    # A different case can produce the same title. Keep the original bundle ID stable.
    example(ws, 'case1', 'File lifecycle 0')
    example(ws, 'case2', 'Buffer allocation')
    first = flow.maintenance(ws, 'demo', 'case1')
    assert first['component_count'] == 4
    assert first['added_ids'] == ['file-lifecycle-0-2']
    assert flow.maintenance(ws, 'demo', 'case1') == first
    runs = ws.path('.agent', 'migration', 'demo', 'runs')
    assert load_json(runs / first['version'] / 'run_manifest.json')['task_ids'] == ['case1']
    assert digest(original) == old_hashes
    assert knowledge(ws, 'demo', original.name, ws.root)[0] == original
    assert knowledge(ws, 'demo', None, ws.root)[0] == current(ws)
    library = current(ws)
    ids = verify_library(library)['bundle_ids']
    assert set(ids) == {'file-lifecycle-0', 'file-lifecycle-1', 'file-lifecycle-2', 'file-lifecycle-0-2'}
    for bundle in ids:
        assert bundle in (library / 'INDEX.md').read_text()
        assert bundle in (library / 'SELECTION.md').read_text()
    assert {c['bundle_id'] for c in load_json(library / 'library_lock.json')['components']} == set(ids)
    assert load_json(library / 'components/file-lifecycle-0/component.json')['provenance']['task_ids'] == ['seed0']
    assert load_json(library / 'components/file-lifecycle-0-2/component.json')['provenance']['task_ids'] == ['case1']
    # Replay after a crash between activation and writing maintenance.json.
    retry = activate_increment(ws, 'demo', 'retry', runs / first['version'] / 'addition')
    assert retry['bundle_ids'] == ids
    assert retry['added_ids'] == []
    second = flow.maintenance(ws, 'demo', 'case2')
    assert second['component_count'] == 5
    assert load_json(runs / second['version'] / 'run_manifest.json')['task_ids'] == ['case2']
    assert verify_library(current(ws))['bundle_ids'] == [*ids, 'buffer-allocation']


@pytest.mark.parametrize('legacy', [True, False])
def test_first_increment_preserves_legacy_or_pinned_shared_base(workspace, legacy):
    ws = workspace
    example(ws, 'seed', 'File lifecycle', initial=True)
    flow.extract(ws, 'demo', 'examples', False)
    source = current(ws)
    other_root = ws.root.parent / 'other'
    other_root.mkdir()
    other = WorkspaceContext(other_root)
    base = other_root / ('libraries/migration/demo' if legacy else '.agent/tasks/case1/shared-library')
    shutil.copytree(source, base)
    example(other, 'case1', 'Buffer allocation')
    result = flow.maintenance(other, 'demo', 'case1')
    assert result['component_count'] == 2
    assert verify_library(current(other))['bundle_ids'] == ['file-lifecycle', 'buffer-allocation']
    assert verify_library(base)['bundle_ids'] == ['file-lifecycle']


def test_combined_policy_is_checked_before_activation(workspace):
    ws = workspace
    example(ws, 'seed', 'File lifecycle', initial=True)
    flow.extract(ws, 'demo', 'examples', False)
    base = current(ws)
    lock = load_json(base / 'library_lock.json')
    lock['policy']['held_out_projects'] = ['case1']
    write_json(base / 'library_lock.json', lock)
    example(ws, 'case1', 'Buffer allocation')
    with pytest.raises(RuntimeError, match='held-out project'):
        flow.maintenance(ws, 'demo', 'case1')
    assert current(ws) == base


def test_maintenance_does_not_activate_on_discard_or_broken_base(workspace):
    ws = workspace
    example(ws, 'case1', 'File lifecycle')
    assert flow.maintenance(ws, 'demo', 'case1')['component_count'] == 1
    base = current(ws)
    example(ws, 'case2', 'No reusable operation', verdict='discard')
    with pytest.raises(RuntimeError, match='保留旧版本'):
        flow.maintenance(ws, 'demo', 'case2')
    assert current(ws) == base
    example(ws, 'case3', 'Buffer allocation')
    (base / 'components/file-lifecycle/README.md').write_text('inconsistent')
    with pytest.raises(RuntimeError, match='inconsistent'):
        flow.maintenance(ws, 'demo', 'case3')
    assert load_json(ws.tasks / 'case3/maintenance.json')['status'] == 'failed'
    assert current(ws) == base
