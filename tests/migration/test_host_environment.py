import os
import sys

import pytest

from component_method.workspace.migration_host import environment, validate_host


def test_host_environment_rejects_root(tmp_path, monkeypatch):
    monkeypatch.setattr(os, 'getuid', lambda: 0)
    with pytest.raises(RuntimeError, match='root'):
        environment(tmp_path, tmp_path, tmp_path)


@pytest.mark.skipif(not os.getuid() or not os.getgid(), reason='host migration requires a non-root user')
def test_validate_host_uses_copy_and_project_python(tmp_path, monkeypatch):
    project = tmp_path / 'test project'
    venv = project / '.venv'
    (venv / 'bin').mkdir(parents=True)
    (venv / 'bin/python').symlink_to(sys.executable)
    (project / 'src').mkdir()
    (project / 'src/probe_fixture.py').write_text('value = 1')
    check = tmp_path / 'check'
    work = check / 'build'
    (work / 'src').mkdir(parents=True)
    (work / 'src/probe_fixture.py').write_text('value = 2')
    monkeypatch.setenv('OPENAI_API_KEY', 'fixture')
    monkeypatch.setenv('PYTHONPATH', str(project / 'src'))
    monkeypatch.setenv('CUDA_HOME', '/fixture/sdk')
    command = '''
    test -z "${OPENAI_API_KEY-}"
    test "$CUDA_HOME" = /fixture/sdk
    test "$(command -v python)" = "$VIRTUAL_ENV/bin/python"
    python -c 'import probe_fixture; print(probe_fixture.value)'
    '''
    result, runtime = validate_host(project, check, command)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == '2'
    assert runtime == {'backend': 'host', 'python': str(venv / 'bin/python')}
    assert not (work / 'src/__pycache__').exists()
    assert (project / 'src/probe_fixture.py').read_text() == 'value = 1'


@pytest.mark.skipif(not os.getuid() or not os.getgid(), reason='host migration requires a non-root user')
def test_validate_host_timeout(tmp_path):
    (tmp_path / 'build').mkdir()
    result, _ = validate_host(tmp_path, tmp_path, 'sleep 10', timeout=1)
    assert result.timed_out and result.returncode != 0


@pytest.mark.skipif(not os.getuid() or not os.getgid(), reason='host migration requires a non-root user')
def test_host_revalidation_uses_clean_copy_and_supports_image_override(tmp_path, monkeypatch):
    from component_method.languages.contracts import ProcessResult
    from component_method.workspace import WorkspaceContext, migration

    ws = WorkspaceContext(tmp_path)
    monkeypatch.delenv('COMPONENT_MIGRATION_BACKEND', raising=False)
    monkeypatch.delenv('COMPONENT_MIGRATION_IMAGE', raising=False)
    monkeypatch.setenv('COMPONENT_MULTILANGUAGE_IMAGE', 'extraction-image')
    (tmp_path / 'main.py').write_text('original')

    def edit(run, library, spec):
        assert spec['backend'] == 'host' and spec['image'] is None
        (run / 'source/main.py').write_text('updated')

    monkeypatch.setattr(migration, '_agent', edit)
    result = migration.execute(ws, 'demo', 'project', project='.', skip_validation=True)
    args = (ws, 'demo', 'project', result['run_id'])
    command = 'test "$(cat main.py)" = updated && printf temporary > main.py'
    assert migration.validate(*args, command=command)['status'] == 'passed'
    assert (tmp_path / result['result'] / 'main.py').read_text() == 'updated'
    assert (tmp_path / 'main.py').read_text() == 'original'

    def docker_check(invocation, check, repository):
        assert repository.runtime_image == 'alternate'
        return ProcessResult(0, '', ''), {}

    monkeypatch.setattr(migration, 'execute_invocation', docker_check)
    assert migration.validate(*args, command='true', image='alternate')['status'] == 'passed'
