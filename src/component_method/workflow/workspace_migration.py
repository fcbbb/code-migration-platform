"""Run migration stages in the workspace captured when the job was queued."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from component_method.component_build.methodology import pipeline
from component_method.workspace import WorkspaceContext
from component_method.workspace.history import prepare_history
from component_method.workspace.libraries import activate
from .json_io import write_json


def extract(ws: WorkspaceContext, scenario: str, kind: str, scan_only: bool) -> dict:
    version = uuid4().hex
    run = ws.path('.agent', 'migration', scenario, 'runs', version)
    run.mkdir(parents=True)
    history = prepare_history(ws, scenario, kind, run)
    if scan_only:
        result = pipeline.scan(history, run)
        result['root'] = str(history.relative_to(ws.root))
        write_json(run.parent / 'scan.json', dict(result, run_id=version))
    else:
        target = ws.path('libraries', 'migration', scenario, 'versions', version)
        args = pipeline.build_parser().parse_args(['--history', str(history), '--runs', str(run),
                                                  '--library', str(target), '--stage', 'all'])
        result = pipeline.run(args)
        if result['status'] != 'ok' or not result.get('verify', {}).get('component_count'):
            raise RuntimeError('未生成可发布的迁移组件，保留旧版本')
        activate(target.parent.parent, version)
    return dict(result, run_id=version)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--scenario', required=True)
    parser.add_argument('--source', choices=['history', 'examples'], default='history')
    parser.add_argument('--scan-only', action='store_true')
    parser.add_argument('--task')
    parser.add_argument('--version')
    parser.add_argument('--validate-run')
    args = parser.parse_args()
    ws = WorkspaceContext(args.workspace)
    if args.task:
        from component_method.workspace.migration import execute, validate
        if args.validate_run:
            result = validate(ws, args.scenario, args.task, args.validate_run)
        else:
            result = execute(ws, args.scenario, args.task, args.version)
    else:
        result = extract(ws, args.scenario, args.source, args.scan_only)
    print(json.dumps(result, ensure_ascii=False))
    return int(result.get('status') == 'failed')


if __name__ == '__main__':
    raise SystemExit(main())
