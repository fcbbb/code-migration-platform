import shutil

import pytest

from component_method.languages.contracts import ProcessResult
from component_method.runtime_paths import REPOSITORY_ROOT
from component_method.workflow.json_io import write_json
from component_method.workspace import WorkspaceContext, migration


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


def test_meson_cold_start_surfaces_agent_failure(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'meson.build').write_text("project('sample', 'c')")
    (root / 'ini.c').write_text('int value;')

    def agent(run, library, spec):
        assert spec['build'] == 'meson.build'
        assert 'meson test' in spec['validate']
        write_json(run / 'agent-summary.json', {'summary': 'Permission denied'})
        return 'fixture'

    monkeypatch.setattr(migration, '_agent', agent)
    with pytest.raises(ValueError, match='Permission denied'):
        migration.execute(WorkspaceContext(root), 'c_to_cpp17', 'project', project='.')


def test_write_probe_uses_migration_identity():
    class Container:
        def exec_run(self, argv, *, user, workdir):
            assert user == '501:501' and workdir == '/workspace'
            return type('Result', (), {'exit_code': 1, 'output': b'Permission denied'})()

    with pytest.raises(RuntimeError, match='501:501.*Permission denied'):
        migration._check_writable(Container(), '501:501')


def test_automatic_cycle_stays_in_workspace(tmp_path, monkeypatch, capsys):
    import json
    import sys

    from component_method.workflow import workspace_migration as flow
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('COMPONENT_MIGRATION_BACKEND', 'host')

    for key in ('OPENAI_API_KEY', 'MODEL_NAME', 'OPENAI_API_BASE'):
        monkeypatch.setenv(key, 'fixture')
    jobs = []
    monkeypatch.setattr(flow.subprocess, 'Popen', lambda args, **kw: jobs.append(args))
    strategies = []

    def agent(run, library, spec):
        strategies.append(spec['strategy'])
        if library:
            assert (library / 'components/demo/README.md').read_text() == 'method'
        (run / 'source/main.c').write_text('changed')
        return 'fixture'

    def extract(ws, scenario, kind, scan_only, *, case_id):
        assert kind == 'corpus' and not scan_only and case_id == result['run_id']
        version = 'a' * 32
        target = ws.path('libraries', 'migration', scenario, 'versions', version)
        write_json(target / 'manifest.json', {'kind': 'methodology', 'components': [{'bundle_id': 'demo'}]})
        write_json(target / 'components/demo/component.json', {})
        (target / 'components/demo/README.md').write_text('method')
        (target / 'library_lock.json').write_text('private paths')
        flow.activate(target.parent.parent, version)
        return {'run_id': version, 'merged': {'component_count': 1}}

    monkeypatch.setattr(flow, 'extract', extract)
    monkeypatch.setattr(migration, '_agent', agent)
    monkeypatch.setattr(migration, 'validate_host', lambda *args: (ProcessResult(0, 'ok', ''), {}))
    first = tmp_path / 'first'
    first.mkdir()
    (first / 'main.c').write_text('original')
    (first / 'Makefile').write_text('test:')
    monkeypatch.setattr(sys, 'argv', ['cli', '--workspace', str(first), '--scenario=demo', '--project=.'])
    assert flow.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'passed' and result['maintenance'] == 'queued'
    assert len(jobs) == 1 and (first / 'main.c').read_text() == 'original'
    monkeypatch.setattr(sys, 'argv', jobs[0][2:])
    assert flow.main() == 0
    assert flow.enqueue(WorkspaceContext(first), 'demo', result['run_id']) == 'completed'
    result = migration.execute(WorkspaceContext(first), 'demo', 'first', project='.', skip_validation=True)
    assert result['status'] == 'unverified'
    assert strategies == ['cold_start', 'component_assisted']
    second = tmp_path / 'second'
    second.mkdir()
    (second / 'main.c').write_text('original')
    (second / 'Makefile').write_text('test:')
    monkeypatch.setattr(migration, 'validate_host', lambda *args: (ProcessResult(1, '', 'failed'), {}))
    result = migration.execute(WorkspaceContext(second), 'demo', 'second', project='.')
    assert strategies[-1] == 'cold_start'
    assert result['status'] == 'failed' and 'case_id' not in result
    assert not (second / '.agent/corpus').exists()
    assert not (tmp_path / '.component-knowledge').exists()


def test_migration_excludes_generated_build_not_source_directories(tmp_path, monkeypatch):
    root = tmp_path / 'project'
    (root / 'build').mkdir(parents=True)
    (root / 'build/config.py').write_text('source')
    (root / 'main.c').write_text('old')
    (root / 'old-build/CMakeFiles').mkdir(parents=True)
    (root / 'old-build/CMakeCache.txt').touch()
    (root / 'old-build/lib.so').symlink_to('lib.so.1')

    def agent(run, library, spec):
        source = run / 'source'
        assert not (source / 'old-build').exists()
        (source / 'main.c').rename(source / 'main.cpp')
        (source / 'out/meson-private').mkdir(parents=True)
        (source / 'out/meson-info').mkdir()
        (source / 'out/lib.so').symlink_to('lib.so.1')
        return 'fixture'

    monkeypatch.setattr(migration, '_agent', agent)
    ws = WorkspaceContext(root)
    result = migration.execute(ws, 'demo', 'project', project='.', skip_validation=True)
    output = root / result['result']
    assert (output / 'main.cpp').is_file() and not (output / 'out').exists()
    assert (output / 'build/config.py').read_text() == 'source'
    (root / 'unsafe').symlink_to(root / 'main.c')
    with pytest.raises(ValueError, match='不支持链接'):
        migration.execute(ws, 'demo', 'project', project='.')


def test_batch_resume_rolls_back_only_interrupted_session(tmp_path, monkeypatch, capsys):
    from component_method.workspace import migration_batches
    monkeypatch.setenv('COMPONENT_WORKSPACES_ROOT', str(tmp_path))
    monkeypatch.setattr(migration_batches, 'BATCH_SIZE', 1)
    root = tmp_path / 'project'
    root.mkdir()
    for name in ['a.c', 'b.c', 'old.txt']:
        (root / name).write_text('original')
    ws = WorkspaceContext(root)
    calls = []

    def agent(run, library, spec):
        calls.append(spec['session'])
        src = run / 'source'
        if len(calls) == 1:
            assert 'a.c' in spec['instructions']
            (src / 'a.c').write_text('done')
            (src / 'new.h').write_text('added')
            (src / 'old.txt').unlink()
        else:
            assert 'b.c' in spec['instructions'] and 'use new.h' in spec['instructions']
            assert spec['image'] == 'image-id'
            assert (src / 'a.c').read_text() == 'done'
            assert (src / 'b.c').read_text() == 'original'
            assert (src / 'new.h').read_text() == 'added'
            assert not (src / 'old.txt').exists()
            if len(calls) == 2:
                (src / 'b.c').write_text('partial')
                (src / 'new.h').unlink()
                raise RuntimeError('interrupted')
            (src / 'b.c').write_text('finished')
        write_json(run / spec['session'] / 'summary.json', {'summary': 'use new.h'})
        return 'image-id'

    monkeypatch.setattr(migration, '_agent', agent)
    with pytest.raises(RuntimeError, match='interrupted'):
        migration.execute(ws, 'demo', 'project', project='.', mode='batch', skip_validation=True)
    run_id = next(ws.tasks.iterdir()).name
    assert f'run_id={run_id}' in capsys.readouterr().err
    with pytest.raises(ValueError, match='不匹配'):
        migration.execute(ws, 'other', 'project', project='.', resume_run_id=run_id)
    result = migration.execute(ws, 'demo', 'project', project='.', resume_run_id=run_id)
    assert result['run_id'] == run_id and len(set(calls)) == 3
    assert (root / result['result'] / 'b.c').read_text() == 'finished'
    assert (root / 'a.c').read_text() == 'original'
    with pytest.raises(ValueError, match='不可续迁'):
        migration.execute(ws, 'demo', 'project', project='.', resume_run_id=run_id)


def test_batch_auto_and_direct(tmp_path):
    from component_method.workspace.migration_batches import plan_batches
    for i in range(99):
        (tmp_path / f'{i}.cpp').touch()
    assert not plan_batches(tmp_path, 'auto')
    (tmp_path / 'CMakeLists.txt').touch()
    batches = plan_batches(tmp_path, 'auto')
    assert [len(batch) for batch in batches] == [30, 30, 30, 10]
    assert batches[0][0] == 'CMakeLists.txt'
    assert not plan_batches(tmp_path, 'direct')
