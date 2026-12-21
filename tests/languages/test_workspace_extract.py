from copy import deepcopy
import json
from pathlib import Path

import pytest

from component_method.workflow.workspace_extract import extract, run
from test_artifact_pipeline import fake_executor, fixture_component


def test_workspace_source_to_reviewed_library(tmp_path, monkeypatch):
    component, review, repo = fixture_component(tmp_path, 'python')
    project = tmp_path / 'projects' / 'demo'
    project.parent.mkdir()
    repo.resolved_root().rename(project)
    for name, function in [('common', 'add'), ('helper', 'plus')]:
        (project / f'{name}.py').write_text(f'''def {function}(a, b):
    if a is None or b is None:
        raise ValueError('missing operand')
    if not isinstance(a, int) or not isinstance(b, int):
        raise TypeError('expected integers')
    result = a + b
    return result
''')
    (project / '.env').write_text('ignored')
    summary = run(tmp_path, 'demo', ['python'], True)
    assert summary['status'] == 'scanned'
    assert summary['packets'] == 1
    task = tmp_path / '.agent/tasks' / summary['task_id']
    assert not (task / 'repository/.env').exists()
    assert not (task / 'outputs').exists()

    from component_method.workflow import workspace_extract as workflow
    with monkeypatch.context() as patch:
        patch.setattr(workflow, 'extract', lambda task, summary, **kwargs: summary)
        original = workflow._analyze
        patch.setattr(workflow, '_analyze', lambda *args: pytest.fail('recomputed unchanged scan'))
        reused = run(tmp_path, 'demo', ['python'], False)
        assert reused['reused_scan'] == task.name and reused['task_id'] != task.name
        patch.setattr(workflow, '_analyze', original)
        source = project / 'common.py'
        text = source.read_text()
        source.write_text(text + '# changed')
        assert run(tmp_path, 'demo', ['python'], False)['reused_scan'] is None
        source.write_text(text)
        cache = task / 'inputs/focus_context_packets.json'
        data = cache.read_bytes()
        cache.write_text('{}')
        assert run(tmp_path, 'demo', ['python'], False)['reused_scan'] is None
        cache.write_bytes(data)

    class Agent:
        def __init__(self, task):
            self.task = task

        def run_workspace_agent(self, **kwargs):
            assert kwargs['workspace_root'] == self.task / 'repository'
            if kwargs.get('agent_role') == 'review':
                return deepcopy(review)
            return {'status': 'ready', 'components': [deepcopy(component)],
                    'workspace_audit': {'checked_files': ['common.py', 'helper.py'], 'gaps': []}}

    result = extract(task, summary, runner=Agent(task), executor=fake_executor, image='fixture')
    assert result['published_count'] == 1
    library = Path(result['library'])
    assert library == task / 'outputs/full_library'
    assert json.loads((library / 'manifest.json').read_text())['repository'] == 'demo'
    from component_method.workspace import WorkspaceContext
    from component_method.workspace.libraries import publish_general
    ws = WorkspaceContext(tmp_path)
    published = publish_general(ws, 'demo', task)
    pointer = tmp_path / 'libraries/general/demo/current.json'
    assert json.loads(pointer.read_text())['version'] == task.name
    assert (published / 'manifest.json').read_bytes() == (library / 'manifest.json').read_bytes()
    invalid = task.parent / 'empty'
    (invalid / 'outputs/full_library').mkdir(parents=True)
    (invalid / 'outputs/full_library/manifest.json').write_text('{}')
    with pytest.raises(ValueError, match='空组件库'):
        publish_general(ws, 'demo', invalid)
    assert json.loads(pointer.read_text())['version'] == task.name
    assert run(tmp_path, 'demo', ['python'], True)['task_id'] != summary['task_id']
    assert (library / 'manifest.json').exists()

    def unavailable(*args):
        raise RuntimeError('validation unavailable')

    retry = run(tmp_path, 'demo', ['python'], True)
    retry_task = tmp_path / '.agent/tasks' / retry['task_id']
    failed = extract(retry_task, retry, runner=Agent(retry_task), executor=unavailable, image='fixture')
    assert failed['status'] == 'validation_failed'
    assert not (retry_task / 'outputs/full_library').exists()


def test_no_cross_file_candidates_needs_no_model(tmp_path):
    project = tmp_path / 'projects/demo'
    project.mkdir(parents=True)
    (project / 'single.py').write_text('def identity(value):\n    return value\n')
    assert run(tmp_path, 'demo', ['python'], False)['status'] == 'no_candidates'


def test_workspace_rejects_external_source_and_output_links(tmp_path):
    root = tmp_path / 'work'
    project = root / 'projects/demo'
    project.mkdir(parents=True)
    outside = tmp_path / 'other.py'
    outside.write_text('pass')
    (project / 'linked.py').symlink_to(outside)
    with pytest.raises(ValueError, match='escapes repository'):
        run(root, 'demo', ['python'], True)
    with pytest.raises(ValueError, match='项目名'):
        run(root, '../demo', ['python'], True)
    second = tmp_path / 'second'
    (second / 'projects/demo').mkdir(parents=True)
    (second / '.agent').symlink_to(tmp_path)
    with pytest.raises(ValueError, match='符号链接'):
        run(second, 'demo', ['python'], True)


def test_direct_repository_ignores_previous_runs(tmp_path):
    source = tmp_path / 'main.py'
    source.write_text('def main(): return 42\n')
    first = run(tmp_path, '.', ['python'], True)
    second = run(tmp_path, '.', ['python'], True)
    assert first['files'] == second['files'] == 1
    assert first['source_sha256'] == second['source_sha256']
    assert second['project'] == tmp_path.name
    assert source.read_text() == 'def main(): return 42\n'


def test_direct_scan_skips_workspace_outputs_only(tmp_path):
    for folder in ('libraries/general/demo', 'libraries/migration/demo', 'results/migrations/demo',
                   'libraries/utils', 'results/models'):
        directory = tmp_path / folder
        directory.mkdir(parents=True)
        (directory / 'main.py').write_text('def main(): return 42\n')
    result = run(tmp_path, '.', ['python'], True)
    assert result['files'] == 2


def test_switch_workspaces_with_same_project_name(tmp_path):
    roots = [tmp_path / name for name in ('a', 'b')]
    for i, root in enumerate(roots):
        project = root / 'projects/demo'
        project.mkdir(parents=True)
        (project / 'main.py').write_text(f'def main(): return {i}\n')
    a, b, again = [run(root, 'demo', ['python'], True) for root in (*roots, roots[0])]
    assert a['source_sha256'] == again['source_sha256'] != b['source_sha256']
    for root, expected in zip(roots, ((a, again), (b,))):
        assert {p.name for p in (root / '.agent/tasks').iterdir()} == {r['task_id'] for r in expected}


def test_parallel_packets_are_ordered_and_report_progress(tmp_path, monkeypatch, capsys):
    from threading import Barrier
    from types import SimpleNamespace
    from component_method.component_build import pipeline
    from component_method.component_build.contracts import RepositoryContext

    barrier = Barrier(3, timeout=5)
    def drafts(request, **kwargs):
        barrier.wait()
        return [SimpleNamespace(status='draft_ready', component_id=request.output_dir.name,
                                artifact=SimpleNamespace(language='python'), to_json=dict)]

    monkeypatch.setenv('COMPONENT_JOB_PROGRESS', '1')
    monkeypatch.setattr(pipeline, 'extract_components', drafts)
    monkeypatch.setattr(pipeline, 'validate_artifact_component', lambda **kwargs: {'status': 'failed'})
    ids = ['p3', 'p1', 'p2']
    packets = [dict(packet_id=name, primary_files=[], primary_units=[]) for name in ids]
    result = pipeline.build_artifact_library(packets=packets, packet_workers=3, agent_runner=None,
                                             repository=RepositoryContext(tmp_path, runtime_image="fixture"),
                                             output_dir=tmp_path/'build', library_dir=tmp_path/'lib')
    assert [r['component_id'] for r in result['results']] == ids
    assert '[验证] p3/p3: failed' in capsys.readouterr().out


def test_agent_limit_shared_across_processes(tmp_path, monkeypatch, capsys):
    import subprocess
    import sys
    from component_method.component_build.scheduling import execution_slot

    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('COMPONENT_MAX_ACTIVE_AGENTS', '1')
    monkeypatch.setenv('COMPONENT_JOB_PROGRESS', '1')
    script = """from component_method.component_build.scheduling import execution_slot
with execution_slot('second'):
    print('entered')
"""
    with execution_slot('first'):
        child = subprocess.Popen([sys.executable, '-c', script], stdout=subprocess.PIPE, text=True)
        assert '等待全局执行槽' in child.stdout.readline()
    output, _ = child.communicate(timeout=5)
    assert child.returncode == 0 and 'entered' in output
    assert 'first 结束' in capsys.readouterr().out


def test_locked_python_dependencies(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from component_method.workflow import python_dependencies as deps

    assert deps.locked_requirements(tmp_path) == b''
    (tmp_path / 'pyproject.toml').write_text('[project]')
    lock = tmp_path / 'uv.lock'
    lock.write_text('[[package]]\nsource = { registry = "https://example.invalid" }')
    with pytest.raises(ValueError, match='PyPI'):
        deps.locked_requirements(tmp_path)
    lock.write_text('[[package]]\nsource = { registry = "https://pypi.org/simple" }')
    export = SimpleNamespace(returncode=0, stdout=b'--extra-index-url https://example.invalid')
    monkeypatch.setattr(deps.subprocess, 'run', lambda *args, **kwargs: export)
    with pytest.raises(ValueError, match='SHA256'):
        deps.locked_requirements(tmp_path)
    export.stdout = b'example==1.0 ' + bytes([92, 10]) + b'    --hash=sha256:' + b'a' * 64
    assert deps.locked_requirements(tmp_path) == export.stdout


@pytest.mark.parametrize('names', [('cpp',), ('java',), ('python', 'cpp', 'java')])
def test_auto_language_discovery(tmp_path, names):
    from component_method.languages.registry import default_registry
    if not set(names) <= set(default_registry().language_ids):
        pytest.skip('optional language backends not installed')
    examples = {'cpp': ('main.cpp', 'int main() { return 0; }'),
                'java': ('Demo.java', 'class Demo { int value() { return 1; } }'),
                'python': ('demo.py', 'def value(): return 1')}
    for name in names:
        path, text = examples[name]
        (tmp_path / path).write_text(text)
    result = run(tmp_path, '.', None, True)
    assert set(result['languages']) == set(names)
    assert result['files'] == len(names)
    if len(names) > 1:
        assert run(tmp_path, '.', ['java'], True)['languages'] == ['java']


def test_no_supported_language(tmp_path):
    (tmp_path / 'main.go').write_text('package main')
    with pytest.raises(ValueError, match='已检查语言'):
        run(tmp_path, '.', None, True)


def test_cpp_database_is_rebased_and_invalidates_scan(tmp_path):
    pytest.importorskip('clang.cindex')
    from component_method.languages.registry import default_registry
    (tmp_path / 'a.cpp').write_text('int constant() { return VALUE; }')
    (tmp_path / 'include').mkdir()
    db = tmp_path / 'compile_commands.json'
    def scan_value(value):
        db.write_text(json.dumps([{'directory': str(tmp_path), 'file': 'a.cpp',
                                   'arguments': ['cc', '-Iinclude', f'-DVALUE={value}', '-c', 'a.cpp']}]))
        return run(tmp_path, '.', None, True)
    first = scan_value(1)
    assert first['files'] == 1 and first['build_files'] == {'cpp': ['compile_commands.json']}
    snapshot = tmp_path / '.agent/tasks' / first['task_id'] / 'repository'
    backend = default_registry().resolve({'language': 'cpp'}).single()
    backend.set_repository(snapshot)
    assert backend.runtime_flags('a.cpp') == ['-I', '/repository/include', '-DVALUE=1']
    assert scan_value(2)['source_sha256'] != first['source_sha256']


def test_local_java_dependencies_only_copy_jars(tmp_path):
    from component_method.workflow.runtime_environment import local_java_dependencies
    libs = tmp_path / 'libs'
    libs.mkdir()
    (libs / 'ok.jar').write_bytes(b'fixture')
    (libs / 'notes.txt').write_text('ignore')
    (libs / 'link.jar').symlink_to(libs / 'ok.jar')
    target = local_java_dependencies(tmp_path, tmp_path / 'deps')
    assert [p.name for p in target.iterdir()] == ['libs-ok.jar']


def test_hash_pinned_requirements_only(tmp_path):
    from component_method.workflow.python_dependencies import locked_requirements
    path = tmp_path / 'requirements.txt'
    path.write_text('example==1.2.3')
    assert not locked_requirements(tmp_path)
    path.write_text('example==1.2.3 --hash=sha256:' + 'a' * 64)
    assert locked_requirements(tmp_path) == path.read_bytes()


def test_auto_runtime_build_once(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from component_method.workflow import runtime_environment as runtime
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setattr(runtime, '_ensure_image', lambda client: ('sha256:base', 'base'))
    client = Mock()
    image = Mock(id='sha256:mixed')
    client.images.get.side_effect = [runtime.docker.errors.ImageNotFound('missing'), image]
    client.images.build.return_value = (image, [])
    assert runtime.default_image(client, {'python'}) == 'sha256:base'
    assert runtime.default_image(client, {'java'}) == image.id
    assert runtime.default_image(client, {'python', 'cpp'}) == image.id
    client.images.build.assert_called_once()
    assert client.images.get.call_args_list[0] == client.images.get.call_args_list[1]
