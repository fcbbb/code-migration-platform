"""Adapt paired user examples to the existing frozen history format."""
import hashlib
import json
from pathlib import Path

from component_method.languages.registry import default_registry
from component_method.source_scan.history_packets import build_packets
from component_method.source_text import decode_source
from component_method.workflow.json_io import write_json

from .corpus import digest, verified
from .libraries import regular_files


def _example(source: Path, output: Path, scenario: str, *, changed=None) -> dict:
    roles = {role: [] for role in ('before', 'after', 'context', 'tests')}
    hashes = {}
    repo = output / 'repo'
    for role, names in roles.items():
        folder = source / role
        if role in ('context', 'tests') and not folder.exists():
            continue
        for path in regular_files(folder):
            if changed is not None and path.relative_to(folder).as_posix() not in changed:
                continue
            relative = path.relative_to(source)
            if any(p.startswith('.') or p in ('node_modules', '__pycache__') for p in relative.parts):
                continue
            if path.stat().st_size > 8 * 1024 * 1024:
                raise ValueError(f'示例文件超过 8 MiB：{path}')
            data = path.read_bytes()
            if not data or b'\0' in data:
                continue
            text, encoding = decode_source(data)
            if encoding != 'utf-8':
                data = text.encode('utf-8')
            dest = repo / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            names.append(relative.as_posix())
            hashes[relative.as_posix()] = hashlib.sha256(data).hexdigest()
    if not roles['before'] or not roles['after']:
        raise ValueError(f'{source.name} 缺少非空 before/after 文本文件')
    if {p[7:]: hashes[p] for p in roles['before']} == {p[6:]: hashes[p] for p in roles['after']}:
        raise ValueError(f'{source.name} 的 before/after 没有变化')
    # A migration may change languages between snapshots, or include helper scripts.
    suffixes = {Path(name).suffix.lower() for name in hashes}
    registry = default_registry()
    selection = registry.resolve({'languages': [{'id': key} for key in registry.language_ids]})
    owners = {}
    for backend, _ in selection.entries:
        extensions = set(backend.scan_policy()['extensions'])
        if backend.language_id == 'cpp':
            extensions.update({'.mu', '.cu', '.cuh', '.muh'})
        elif backend.language_id == 'python':
            extensions.add('.pyi')
        for suffix in sorted(extensions & suffixes):
            if suffix in owners:
                raise ValueError(f'{source.name} 文件类型 {suffix} 匹配多个语言后端')
            owners[suffix] = backend
    if not owners:
        raise ValueError(f'{source.name} 未找到受支持的源码文件，请检查语言后端或提供冻结 history')
    packet = build_packets(repo, {'capability': source.name, 'portable': True}, source.name, roles,
                           scenario=scenario, owners=owners)
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    row = {'task_id': source.name, 'capability': source.name, 'packet': packet,
           'source': {'repo': source.name, 'commit': digest}}
    write_json(output / 'example.json', {**row, 'schema': 'migration-history-example-v1',
               'generated_by': __name__, 'scenario': scenario, 'workspace': 'repo', 'files': roles, 'sha256': hashes})
    return row


def prepare_history(ws, scenario: str, kind: str, run: Path, *, case_id: str | None = None) -> Path:
    if case_id is not None and kind != 'corpus':
        raise ValueError('增量维护仅支持已验证案例')
    source = (ws.path('.agent', 'corpus', 'migrations', scenario) if kind == 'corpus'
              else ws.path('migrations', scenario, kind))
    if kind == 'history':
        # Frozen inputs stay read-only; the pipeline writes only to the run directory.
        ws.path('migrations', scenario, kind, 'index.json')
        for _ in regular_files(source / 'examples'):
            pass
        return source
    if kind not in ('examples', 'corpus') or not source.is_dir():
        raise ValueError('缺少迁移示例：请选择已有的 history、examples 或 corpus')
    history = run / 'history'
    examples = []
    cases = (sorted(source.iterdir()) if case_id is None else
             [ws.path('.agent', 'corpus', 'migrations', scenario, case_id)])
    for path in cases:
        if path.is_symlink():
            raise ValueError('迁移示例不支持符号链接')
        if path.is_dir() and not path.name.startswith('.'):
            if kind == 'corpus' and not verified(path):
                continue
            changed = None
            if kind == 'corpus':
                # Full repositories often contain unchanged build helpers in other languages.
                before, after = digest(path / 'before'), digest(path / 'after')
                changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
                if not changed.intersection(before) or not changed.intersection(after):
                    changed = None
            examples.append(_example(path, history / 'examples' / path.name, scenario, changed=changed))
    if not examples:
        raise ValueError('没有可用于抽取的迁移案例')
    write_json(history / 'index.json', {'schema': 'migration-history-corpus-v1', 'generated_by': __name__,
               'scenario': scenario, 'library_id': scenario, 'examples': examples,
               'policy': {'library_source_repos': [r['task_id'].removesuffix('.git') for r in examples],
                          'held_out_repos': []}})
    return history
