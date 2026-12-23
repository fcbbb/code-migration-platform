import json

import pytest

from component_method.workspace import WorkspaceContext
from component_method.workspace.history import prepare_history


@pytest.mark.parametrize('kind', ['examples', 'corpus'])
def test_mixed_history_routes_files_and_keeps_stubs(tmp_path, kind):
    pytest.importorskip('clang.cindex')
    ws = WorkspaceContext(tmp_path)
    root = (tmp_path / 'migrations/demo/examples' if kind == 'examples'
            else tmp_path / '.agent/corpus/migrations/demo') / 'case'
    for index, role in enumerate(('before', 'after')):
        folder = root / role
        folder.mkdir(parents=True)
        (folder / 'core.cpp').write_text(f'int core() {{ return {index}; }}\n')
        (folder / 'build.py').write_text(f'def build():\n    return {index}\n')
        (folder / 'api.pyi').write_text(f'def api{index}() -> int: ...\n')
        (folder / 'opaque.stub').write_text(f'opaque {index}\n')
        (folder / 'config.h').write_text(f'#define VERSION {index}\n')
    (root / 'validation.json').write_text('{"status":"passed"}')
    history = prepare_history(ws, 'demo', kind, tmp_path / 'run')
    packet_path = history / 'examples/case/inputs/focus_context_packets.json'
    payload = json.loads(packet_path.read_text())
    assert payload['language'] == 'mixed'
    assert payload['packet_count'] == 1
    packet = payload['packets'][0]
    for role, key in [('after', 'focus_units'), ('before', 'context_units')]:
        units = {unit['file_id']: unit for unit in packet[key]}
        for name, language in [('core.cpp', 'cpp'), ('build.py', 'python'), ('api.pyi', 'python')]:
            unit = units[f'{role}/{name}']
            assert not unit.get('fallback')
            assert unit['language'] == language
            assert unit['backend_id'].startswith(language + '@')
        assert units[f'{role}/config.h']['language'] == 'cpp'
        assert units[f'{role}/opaque.stub']['fallback']
        assert units[f'{role}/opaque.stub']['language'] == 'text'


def test_symbol_free_history_keeps_file_spans(tmp_path):
    pytest.importorskip('clang.cindex')
    ws = WorkspaceContext(tmp_path)
    for role in ('before', 'after'):
        folder = tmp_path / 'migrations/demo/examples/case' / role
        folder.mkdir(parents=True)
        (folder / 'config.h').write_text(f'#define NAME "{role}"\n#define VERSION 1\n')
    history = prepare_history(ws, 'demo', 'examples', tmp_path / 'run')
    packet_path = history / 'examples/case/inputs/focus_context_packets.json'
    payload = json.loads(packet_path.read_text())
    assert payload['language'] == 'cpp'
    unit, = payload['packets'][0]['focus_units']
    assert unit['fallback'] and unit['line_end'] == 2
    assert unit['language'] == 'cpp'


def test_no_supported_backend_still_rejected(tmp_path):
    ws = WorkspaceContext(tmp_path)
    for role in ('before', 'after'):
        folder = tmp_path / 'migrations/demo/examples/case' / role
        folder.mkdir(parents=True)
        (folder / 'readme.txt').write_text(role)
    with pytest.raises(ValueError, match='未找到受支持的源码文件'):
        prepare_history(ws, 'demo', 'examples', tmp_path / 'run')
