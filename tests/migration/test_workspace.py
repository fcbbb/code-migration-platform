import shutil

import pytest

from component_method.languages.contracts import ProcessResult
from component_method.runtime_paths import REPOSITORY_ROOT
from component_method.workflow.json_io import write_json
from component_method.workspace import WorkspaceContext
from component_method.workspace import migration


def test_system_and_collection_are_not_projects(tmp_path, monkeypatch):
    monkeypatch.setenv('COMPONENT_WORKSPACES_ROOT', str(tmp_path))
    for path in (REPOSITORY_ROOT, REPOSITORY_ROOT / 'src', REPOSITORY_ROOT.parent, tmp_path):
        with pytest.raises(ValueError):
            WorkspaceContext(path)


def test_migration_can_be_revalidated_after_copy(tmp_path, monkeypatch):
    root = tmp_path / 'first'
    task = root / 'migrations/demo/tasks/one'
    write_json(task / 'task.json', {'instructions': 'update', 'image': 'local', 'validate': 'test -s main.py'})
    write_json(root / 'libraries/migration/demo/manifest.json', {'components': [{'bundle_id': 'demo'}]})
    (task / 'source').mkdir()
    original = task / 'source/main.py'
    original.write_text('old')

    def agent(run, library, spec):
        assert library == root / 'libraries/migration/demo'
        (run / 'source/main.py').write_text('new')
        return 'sha256:fixture'

    def check(invocation, work, repository):
        assert repository.runtime_image == 'sha256:fixture'
        assert invocation.argv[-1] == 'test -s main.py'
        assert (work / 'build/main.py').read_text() == 'new'
        (work / 'build/main.py').write_text('changed by tests')
        return ProcessResult(0, 'ok', ''), {}

    monkeypatch.setattr(migration, '_agent', agent)
    monkeypatch.setattr(migration, 'execute_invocation', check)
    first = migration.execute(WorkspaceContext(root), 'demo', 'one', 'legacy')
    assert first['status'] == 'passed' and original.read_text() == 'old'
    restored = tmp_path / 'restored'
    shutil.copytree(root, restored)
    root.rename(tmp_path / 'unavailable')
    second = migration.validate(WorkspaceContext(restored), 'demo', 'one', first['run_id'])
    assert first['check_id'] != second['check_id'] and second['status'] == 'passed'
    assert len(list(restored.glob('reports/migrations/demo/one/*/checks/*/report.json'))) == 2
