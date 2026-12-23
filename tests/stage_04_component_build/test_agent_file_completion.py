import json
from unittest.mock import Mock

import pytest

from component_method.agent_runtime import AgentRunResult
from component_method.component_build.extraction import runner


@pytest.fixture(params=['host', 'container'])
def stage(request, tmp_path, monkeypatch):
    instance = object.__new__(runner.ComponentAgentRunner)
    instance.stage_runtime = request.param
    instance.model = instance.image_tag = instance.image_id = 'fixture'
    instance.timeout_seconds = 60
    instance.backend_name = 'dsh'
    instance.backend = Mock()
    instance.backend.runtime_identity.return_value = 'fixture'
    instance.agent_config_identity = Mock(return_value='fixture')
    instance._effective_system_prompt = Mock(return_value='fixture')
    instance._write_host_runtime_environment = Mock()
    instance._ensure_image = Mock()
    instance._configure_runtime = Mock()
    instance._image_volume_tmpfs = Mock(return_value={})
    instance.docker_client = instance.gold = Mock()
    monkeypatch.setattr(runner, 'stage_runtime_reason', lambda: 'explicit')
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    output = tmp_path / 'output'
    output.mkdir()

    def run(status='NoValidatedSubmission', manifest='{"status":"no_component","components":[]}', *, modify=False):
        def backend(req):
            if modify:
                (workspace / 'unexpected').touch()
            if manifest is not None:
                (req.submission_directory / 'manifest.json').write_text(manifest)
            return AgentRunResult(
                status=status, session_id='fixture', final_output='done', messages=[], tool_calls=[],
                model_calls=1, input_tokens=None, output_tokens=None, reported_cost_usd=None,
                completion_validated=status == 'Submitted', error=None if status == 'Submitted' else status,
            )

        instance.backend.run.side_effect = backend
        execute = getattr(instance, f'_run_{request.param}_workspace_agent')
        return execute(workspace_root=workspace, output_dir=output, task='extract', task_label='fixture')

    return request.param, output, run


def test_missing_marker_accepts_checked_files_and_preserves_backend_status(stage):
    _, output, run = stage
    (output / 'failure.json').write_text('{}')
    assert run() == {'status': 'no_component', 'components': []}
    record = json.loads((output / 'agent_status.json').read_text())
    assert record['exit_status'] == record['error'] == 'NoValidatedSubmission'
    assert record['file_submission_validated'] is True
    assert not (output / 'failure.json').exists()


@pytest.mark.parametrize('status,manifest,failure', [
    ('NoValidatedSubmission', None, 'InvalidSubmission'),
    ('NoValidatedSubmission', '{"components":[{}]}', 'InvalidSubmission'),
    ('Submitted', '{}', 'InvalidSubmission'),
    ('AgentProcessError', '{"components":[]}', 'AgentProcessError'),
    ('Timeout', '{"components":[]}', 'Timeout'),
])
def test_failure_does_not_publish_or_reuse_result(stage, status, manifest, failure):
    _, output, run = stage
    (output / 'agent_result.json').write_text('{}')
    with pytest.raises(RuntimeError):
        run(status, manifest)
    assert not (output / 'agent_result.json').exists()
    assert json.loads((output / 'failure.json').read_text())['status'] == failure
    assert json.loads((output / 'agent_status.json').read_text())['exit_status'] == status


def test_missing_marker_does_not_bypass_runtime_guards(stage):
    runtime, output, run = stage
    if runtime == 'host':
        with pytest.raises(RuntimeError, match='modified the read-only workspace'):
            run(modify=True)
    else:
        old = output / 'file_submissions' / 'previous'
        old.mkdir(parents=True)
        (old / 'manifest.json').write_text('{"components":[]}')
        (output / 'trajectory.json').write_text('{}')
        (output / 'dsh_session.json').write_text('{"session_id":"previous"}')
        with pytest.raises(RuntimeError, match='previous manifest'):
            run(manifest=None)
        assert run()['status'] == 'no_component'
