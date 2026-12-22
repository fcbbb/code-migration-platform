"""Exercise the release scripts with a recording Docker CLI, without a daemon."""
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def bundle(tmp_path_factory):
    root = tmp_path_factory.mktemp('offline')
    for name in ('tools/build_offline.sh', 'dsh/plugins/component-method-console/src/terminal.js',
                 'src/component_method/component_build/submission.py',
                 'src/component_method/languages/python/submission_support.py',
                 'src/component_method/task_execution/runtime_support/runtime_image/Dockerfile'):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, root / name)
    shutil.copytree(ROOT / 'docker', root / 'docker')
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    subprocess.run(['git', 'add', 'src', 'tools'], cwd=root, check=True)
    cli = root / 'docker-cli'
    cli.mkdir()
    (cli / 'stat').write_text('#!/bin/sh\nprintf "1000\\n"\n')
    (cli / 'docker').write_text(r'''#!/bin/bash
set -eu
printf '%s\n' "$*" >> "$LOG"
case "$1 $2" in
  'buildx version') ;;
  'buildx build')
    tag=${@: -2:1}
    [[ "$*" == *"--platform linux/${tag##*-} "* ]]
    if [[ "$tag" == component-method/console:* ]]; then
      test -f "${!#}/dsh/plugins/component-method-console/src/terminal.js"
    fi
    grep -Eq '^FROM (console_runtime|repo_tools)$' "${!#}/Dockerfile" ;;
  'run --rm') [[ "$*" == *'--network none'* ]]; printf 'FROM repo_tools\n' ;;
  'image inspect')
    [[ "$3" == --format ]] || exit 1
    tag=${!#}
    printf 'linux/%s\n' "${tag##*-}" ;;
  'save -o') printf '%s\n' "$4" "$5" > "$3" ;;
  'version --format') printf '%s\n' "$HOST_PLATFORM" ;;
  'load -i'|'run -d'|'run -it'|logs*) ;;
  *) exit 2 ;;
esac
''')
    for file in cli.iterdir():
        file.chmod(0o755)
    env = dict(os.environ, PATH=f'{cli}:{os.environ["PATH"]}', LOG=str(root / 'build.log'))
    subprocess.run(['./tools/build_offline.sh'], cwd=root, env=env, check=True)
    with tarfile.open(next((root / 'dist').glob('*-linux-amd64-arm64.tar.gz'))) as archive:
        archive.extractall(root, filter='data')
    return root / 'component-method-offline', env


@pytest.mark.parametrize('arch', ['amd64', 'arm64'])
def test_loads_only_native_images(bundle, tmp_path, arch):
    directory, env = bundle
    release = (directory / 'release.txt').read_text().strip()
    tags = [f'component-method/{image}:{release}-{arch}' for image in ('console', 'toolchains')]
    assert (directory / 'images' / f'{arch}.tar').read_text().splitlines() == tags
    log = tmp_path / 'docker.log'
    subprocess.run(['./start.sh'], cwd=directory, check=True,
                   env=dict(env, HOST_PLATFORM=f'linux/{arch}', LOG=str(log)))
    calls = log.read_text().splitlines()
    assert [call for call in calls if call.startswith('load ')] == [f'load -i images/{arch}.tar']
    run = next(call for call in calls if call.startswith('run '))
    assert '--pull=never' in run and all(tag in run for tag in tags)
    assert '-e COMPONENT_MIGRATION_BACKEND=docker ' in run
    assert f'-e COMPONENT_MULTILANGUAGE_IMAGE={tags[1]} ' in run
    assert ' -p 127.0.0.1:3080:3080 ' in run and calls[-1].startswith('logs -f ')


def test_cli_runs_in_foreground_without_web_or_secret_arguments(bundle, tmp_path):
    directory, env = bundle
    log = tmp_path / 'docker.log'
    env = dict(env, HOST_PLATFORM='linux/arm64', LOG=str(log), OPENAI_API_KEY='fixture-secret')
    subprocess.run(['./start.sh', '--cli'], cwd=directory, check=True, env=env)
    calls = log.read_text().splitlines()
    run = calls[-1]
    assert run.startswith('run -it --no-healthcheck ') and run.endswith(' --cli')
    assert ' -p ' not in run and ' -d ' not in run and 'fixture-secret' not in run
    assert '-e OPENAI_API_KEY ' in run and '-e COMPONENT_MIGRATION_BACKEND=docker ' in run
    assert f'-v {directory}/workspaces:{directory}/workspaces' in run


def test_invalid_mode_does_not_start_web(bundle, tmp_path):
    directory, env = bundle
    log = tmp_path / 'docker.log'
    result = subprocess.run(['./start.sh', '--clii'], cwd=directory, env=dict(env, LOG=str(log)))
    assert result.returncode == 2 and not log.exists()


def test_unknown_platform_stops_before_loading(bundle, tmp_path):
    directory, env = bundle
    log = tmp_path / 'docker.log'
    result = subprocess.run(['./start.sh'], cwd=directory, env=dict(env, HOST_PLATFORM='linux/s390x', LOG=str(log)))
    assert result.returncode != 0
    assert len(log.read_text().splitlines()) == 1
