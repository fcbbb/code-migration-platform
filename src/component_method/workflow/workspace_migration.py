"""Run migration stages in the workspace captured when the job was queued."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from component_method.component_build.methodology import pipeline
from component_method.workspace import WorkspaceContext
from component_method.workspace.history import prepare_history
from component_method.workspace.libraries import activate, activate_increment

from .json_io import load_json, write_json


def extract(ws: WorkspaceContext, scenario: str, kind: str, scan_only: bool, *, case_id: str | None = None) -> dict:
    version = uuid4().hex
    run = ws.path('.agent', 'migration', scenario, 'runs', version)
    run.mkdir(parents=True)
    # Keep manual extraction separate from automatic post-migration maintenance.
    if case_id is not None:
        return _run_extraction(ws, scenario, kind, scan_only, run, case_id)
    progress = run / 'progress.json'
    info = {'source': kind, 'scan_only': scan_only}
    write_json(progress, dict(info, status='running'))
    try:
        result = _run_extraction(ws, scenario, kind, scan_only, run, case_id)
    except Exception:
        write_json(progress, dict(info, status='failed'))
        raise
    if scan_only:
        write_json(progress, dict(info, status='scanned'))
    else:
        write_json(progress, dict(info, status='published', published_count=result['verify']['component_count']))
    return result


def _run_extraction(ws, scenario, kind, scan_only, run, case_id):
    version = run.name
    history = prepare_history(ws, scenario, kind, run, case_id=case_id)
    if scan_only:
        result = pipeline.scan(history, run)
        result['root'] = str(history.relative_to(ws.root))
        write_json(run.parent / 'scan.json', dict(result, run_id=version))
    else:
        # Never expose the single-case output as the active scenario library.
        target = (run / 'addition' if case_id is not None else
                  ws.path('libraries', 'migration', scenario, 'versions', version))
        args = pipeline.build_parser().parse_args(['--history', str(history), '--runs', str(run),
                                                  '--library', str(target), '--stage', 'all'])
        result = pipeline.run(args)
        if result['status'] != 'ok' or not result.get('verify', {}).get('component_count'):
            raise RuntimeError('未生成可发布的迁移组件，保留旧版本')
        if case_id is None:
            activate(target.parent.parent, version)
        else:
            snapshot = ws.path('.agent', 'tasks', case_id, 'shared-library')
            result['merged'] = activate_increment(ws, scenario, version, target,
                                                  shared_snapshot=snapshot if snapshot.is_dir() else None)
    return dict(result, run_id=version)


def maintenance(ws, scenario, case_id):
    from component_method.workspace.corpus import verified
    case = ws.path('.agent', 'corpus', 'migrations', scenario, case_id)
    if not verified(case):
        raise ValueError('没有通过验证的迁移案例')
    state = ws.path('.agent', 'tasks', case_id, 'maintenance.json')
    directory = ws.path('.agent', 'migration', scenario)
    directory.mkdir(parents=True, exist_ok=True)
    with FileLock(str(ws.path('.agent', 'migration', scenario, 'maintenance.lock'))):
        if state.exists() and load_json(state)['status'] == 'completed':
            return load_json(state)
        write_json(state, {'status': 'running'})
        try:
            result = extract(ws, scenario, 'corpus', False, case_id=case_id)
            outcome = {'status': 'completed', 'version': result['run_id'],
                       'component_count': result['merged']['component_count'],
                       'added_ids': result['merged'].get('added_ids')}
        except Exception as exc:
            write_json(state, {'status': 'failed', 'error': str(exc)})
            raise
        write_json(state, outcome)
        return outcome


def enqueue(ws, scenario, case_id):
    state = ws.path('.agent', 'tasks', case_id, 'maintenance.json')
    if state.exists() and load_json(state)['status'] in ('queued', 'running', 'completed'):
        return load_json(state)['status']
    if not all(os.getenv(key) for key in ('MODEL_NAME', 'OPENAI_API_BASE', 'OPENAI_API_KEY')):
        write_json(state, {'status': 'pending', 'reason': '缺少抽取模型配置'})
        return 'pending'
    write_json(state, {'status': 'queued'})
    try:
        with ws.path('.agent', 'tasks', case_id, 'maintenance.log').open('ab') as log:
            subprocess.Popen([sys.executable, '-m', 'component_method.workflow.workspace_migration',
                              '--workspace', str(ws.root), f'--scenario={scenario}', f'--maintain={case_id}'],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=True, close_fds=True)
    except OSError as exc:
        write_json(state, {'status': 'failed', 'error': str(exc)})
        raise
    return 'queued'


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--scenario', required=True)
    parser.add_argument('--source', choices=['history', 'examples', 'corpus'], default='history')
    parser.add_argument('--scan-only', action='store_true')
    parser.add_argument('--task')
    parser.add_argument('--skip-validation', action='store_true')
    parser.add_argument('--maintain')
    parser.add_argument('--project')
    parser.add_argument('--instructions')
    parser.add_argument('--image')
    parser.add_argument('--command')
    parser.add_argument('--version')
    parser.add_argument('--mode', choices=('auto', 'direct', 'batch', 'codemeepo'), default='auto')
    parser.add_argument('--config-ref')
    parser.add_argument('--resume-run')
    parser.add_argument('--validate-run')
    args = parser.parse_args()
    ws = WorkspaceContext(args.workspace)
    if args.project is not None:
        args.task = args.task or ws.project(args.project).name
    if args.validate_run and not args.task:
        parser.error('--validate-run requires --task')
    if args.mode == 'codemeepo' and (args.command or args.image):
        parser.error('CodeMeepo uses the configured validation commands and image')
    if (args.mode == 'codemeepo' or args.config_ref) and (not args.project or args.maintain or args.validate_run or args.scan_only):
        parser.error('CodeMeepo requires a project migration')
    if args.maintain:
        result = maintenance(ws, args.scenario, args.maintain)
    elif args.task:
        from component_method.workspace.migration import execute, validate
        if args.validate_run:
            result = validate(ws, args.scenario, args.task, args.validate_run,
                              image=args.image, command=args.command)
        else:
            result = execute(ws, args.scenario, args.task, args.version,
                             project=args.project, instructions=args.instructions, skip_validation=args.skip_validation,
                             mode=args.mode, resume_run_id=args.resume_run, config_ref=args.config_ref)
        if result.get('case_id') and result.get('mode') != 'codemeepo':
            try:
                result['maintenance'] = enqueue(ws, args.scenario, result['case_id'])
            except Exception as exc:  # noqa: BLE001 - maintenance must not invalidate a finished migration
                result['knowledge_error'] = str(exc)
    else:
        result = extract(ws, args.scenario, args.source, args.scan_only)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') == 'failed')


if __name__ == '__main__':
    raise SystemExit(main())
