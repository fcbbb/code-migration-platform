"""Extract reviewed components from a source project in a DSH workspace."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from component_method.component_build.scheduling import limit, progress
from component_method.languages.cache import CachingSourceBackend
from component_method.languages.graph import GraphBackend
from component_method.languages.registry import default_registry, discover_build_files
from component_method.protocol_candidates.extraction import pack_protocol_candidates
from component_method.protocol_candidates.protocol_recall import recall_candidates
from component_method.signal_analysis import ast_signal, clone_signal
from component_method.source_scan.scanning import source_files, task_backends
from component_method.workflow.json_io import write_json
from component_method.workspace import WorkspaceContext
from component_method.workspace.libraries import publish_general


# Bump when the signal, recall or packet format changes.
SCAN_VERSION = 1
SCAN_OUTPUTS = ('candidates/protocol_candidates_v2.json', 'inputs/focus_context_packets.json')


def _reuse_scan(task, key):
    # Only completed scan-only tasks are sources. Read once and copy the
    # checked bytes, never share writable files with a previous job.
    for previous in task.parent.glob('source-*'):
        if previous == task or previous.is_symlink():
            continue
        try:
            summary = previous / 'summary.json'
            if not summary.is_file() or summary.is_symlink():
                continue
            old = json.loads(summary.read_bytes())
            if not isinstance(old, dict) or old.get('status') != 'scanned' or old.get('scan_key') != key:
                continue
            files = [previous / name for name in SCAN_OUTPUTS]
            if any(not f.is_file() or f.resolve() != f for f in files):
                continue
            data = [f.read_bytes() for f in files]
            if [hashlib.sha256(b).hexdigest() for b in data] != old.get('scan_hashes'):
                continue
            candidates = json.loads(data[0])['candidates']
            packets = json.loads(data[1])['packets']
            if not isinstance(candidates, list) or not isinstance(packets, list):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        return previous.name, candidates, packets
    return None


def scan(project: Path, task: Path, languages: list[str] | None, *, excludes=None, reuse=False) -> dict:
    registry = default_registry()
    requested = registry.language_ids if languages is None else languages
    selection = task_backends({'languages': [{'id': name, 'exclude': excludes or ['.agent/**']} for name in requested]},
                              registry=registry)
    snapshot = task / 'repository'
    snapshot.mkdir()
    sources = {backend.language_id: [] for backend, _ in selection.entries}
    hashes = {}
    for entry, backend in source_files(project, '.', selection):
        file_id = entry['file_id']
        target = snapshot / file_id
        target.parent.mkdir(parents=True, exist_ok=True)
        data = entry['source_code'].encode('utf-8')
        target.write_bytes(data)
        hashes[file_id] = hashlib.sha256(data).hexdigest()
        sources[backend.language_id].append(entry)
    if not hashes:
        raise ValueError(f'未找到符合条件的源码文件：{project.name}，已检查语言：{", ".join(requested)}')
    languages = [name for name, files in sources.items() if files]
    file_count = len(hashes)
    if 'cpp' in languages:
        # Rebase the already parsed compiler options, never copy executable commands.
        cpp = next(b for b, _ in selection.entries if b.language_id == 'cpp')
        if cpp.commands:
            records = []
            for name, flags in sorted(cpp.commands.items()):
                if name not in hashes:
                    continue
                args = [str(Path(flag).relative_to(project)) if Path(flag).is_relative_to(project) else flag
                        for flag in flags]
                records.append({'directory': '.', 'file': name, 'arguments': ['c++', *args]})
            write_json(snapshot / 'compile_commands.json', records)
            hashes['compile_commands.json'] = hashlib.sha256((snapshot / 'compile_commands.json').read_bytes()).hexdigest()
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    write_json(task / 'inputs/source_manifest.json', {'project': project.name, 'files': hashes, 'sha256': digest})
    key = [SCAN_VERSION, project.name, languages, digest]
    cached = _reuse_scan(task, key) if reuse else None
    if cached:
        previous, candidates, packets = cached
        progress(f'[扫描] 复用 {previous} 的候选和上下文包')
    else:
        candidates, packets = _analyze(selection, sources, snapshot)
    write_json(task / 'candidates/protocol_candidates_v2.json', {'candidates': candidates})
    write_json(task / 'inputs/focus_context_packets.json', {'packets': packets})
    scan_hashes = [hashlib.sha256((task / name).read_bytes()).hexdigest() for name in SCAN_OUTPUTS]
    return {'build_files': discover_build_files(project, languages), 'project': project.name, 'task_id': task.name, 'source_sha256': digest,
            'scan_key': key, 'scan_hashes': scan_hashes, 'reused_scan': cached[0] if cached else None,
            'languages': languages, 'files': file_count, 'candidates': len(candidates), 'packets': len(packets)}


def _analyze(selection, sources, snapshot):
    candidates = []
    for raw, _ in selection.entries:
        files = sources[raw.language_id]
        if not files:
            continue
        backend = CachingSourceBackend(raw)
        backend.set_repository(snapshot)
        units = [unit for row in files for unit in backend.extract_units(row['file_id'], row['source_code'])]
        graph = GraphBackend(backend, units)
        signals = [graph.signal(module.cluster_evidence(files, backend=graph, max_stream_frequency=32))
                   for module in (clone_signal, ast_signal)]
        recalled = graph.candidates(recall_candidates(files, signals, backend=graph))
        candidates.extend(recalled['candidates'])
    return candidates, pack_protocol_candidates(candidates)


def extract(task: Path, summary: dict, *, runner=None, executor=None, image=None, project=None) -> dict:
    from component_method.component_build.contracts import RepositoryContext
    from component_method.component_build.pipeline import build_artifact_library
    from component_method.workflow.runtime_environment import prepare_runtime

    snapshot = task / 'repository'
    packets = json.loads((task / 'inputs/focus_context_packets.json').read_text())['packets']
    if runner is None:
        from component_method.component_build.extraction.runner import ComponentAgentRunner

        required = ['MODEL_NAME', 'OPENAI_API_BASE', 'OPENAI_API_KEY']
        missing = [name for name in required if not os.environ.get(name)]
        if missing:
            raise ValueError('缺少抽取运行配置：' + ', '.join(missing))

    if executor is not None and image:
        repository = RepositoryContext(snapshot, runtime_image=image)
    else:
        override = image or os.environ.get('COMPONENT_MULTILANGUAGE_IMAGE')
        repository = prepare_runtime(snapshot, project, packets, override)
        write_json(task / 'inputs/runtime.json', {
            'image': repository.runtime_image,
            'languages': sorted({p['language'] for p in packets}),
            **repository.metadata,
        })
    if runner is None:
        runner = ComponentAgentRunner(model=os.environ['MODEL_NAME'], api_key=os.environ['OPENAI_API_KEY'],
                                      base_url=os.environ['OPENAI_API_BASE'], repository_root=snapshot)
    workers = min(limit('COMPONENT_PACKET_WORKERS'), limit('COMPONENT_MAX_ACTIVE_AGENTS'), len(packets))
    progress(f'[调度] {len(packets)} 个 Packet，并发 {workers}')
    result = build_artifact_library(packet_workers=workers, packets=packets,
                                    repository=repository,
                                    agent_runner=runner, executor=executor, output_dir=task / 'runs/build',
                                    library_dir=task / 'outputs/full_library',
                                    repository_id=summary['project'], source_commit='sha256:' + summary['source_sha256'])
    failed = sum(entry['status'] == 'failed' for entry in result['results'])
    status = 'published' if result['published_count'] else 'no_components'
    if failed and not result['published_count']:
        status = 'validation_failed'
    return {**summary, 'status': status, 'validation_failures': failed,
            'published_count': result['published_count'], 'library': result['library']}


def run(root: Path, project: str, languages: list[str] | None, scan_only: bool) -> dict:
    workspace = WorkspaceContext(root)
    source = workspace.project(project)
    project = source.name
    tasks = workspace.tasks
    tasks.mkdir(parents=True, exist_ok=True)
    prefix = re.sub(r'[^a-zA-Z0-9_-]', '_', project)[:48]
    task = Path(tempfile.mkdtemp(prefix=f'source-{prefix}-', dir=tasks))
    summary = {'project': project, 'task_id': task.name, 'status': 'scanning'}
    write_json(task / 'summary.json', summary)
    try:
        summary = scan(source, task, languages, excludes=workspace.scan_excludes(source), reuse=not scan_only)
        if not summary['packets']:
            summary.update(status='no_candidates', published_count=0)
        elif scan_only:
            summary.update(status='scanned')
        else:
            write_json(task / 'summary.json', dict(summary, status='extracting'))
            print(json.dumps(summary, ensure_ascii=False), flush=True)
            summary = extract(task, summary, project=source)
            if summary.get('status') == 'published' and not summary['validation_failures']:
                summary['published_library'] = str(publish_general(workspace, project, task))
    except Exception as exc:
        write_json(task / 'summary.json', dict(summary, status='failed', error=type(exc).__name__))
        raise
    write_json(task / 'summary.json', summary)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--project', default='.')
    parser.add_argument('--language', action='append', choices=['python', 'cpp', 'java'])
    parser.add_argument('--scan-only', action='store_true')
    args = parser.parse_args()
    result = run(args.workspace, args.project, args.language, args.scan_only)
    print(json.dumps(result, ensure_ascii=False))
    if result['status'] == 'validation_failed':
        raise SystemExit(1)
