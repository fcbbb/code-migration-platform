"""Prepare locked public Python wheels separately from offline smoke tests."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib

import docker
from filelock import FileLock

from component_method.component_build.scheduling import execution_slot, progress
from component_method.task_execution.runtime_support.build_helpers import _ensure_image


def locked_requirements(project: Path) -> bytes:
    files = [project / name for name in ('pyproject.toml', 'uv.lock')]
    if not all(p.is_file() and not p.is_symlink() for p in files):
        requirements = project / 'requirements.txt'
        if not requirements.is_file() or requirements.is_symlink():
            return b''
        # Portable lock format: exact pins and SHA256 hashes only. Do not
        # resolve unpinned versions, include files or follow index directives.
        lines = requirements.read_text().replace('\\\n', ' ').splitlines()
        pins = [line.strip() for line in lines if line.strip() and not line.lstrip().startswith('#')]
        if not all(re.fullmatch(r'[\w.-]+==[\w.+!-]+(?:\s+--hash=sha256:[0-9a-f]{64})+', line)
                   for line in pins):
            progress('[依赖] requirements.txt 未完整锁定版本和 SHA256，跳过自动安装')
            return b''
        return '\n'.join(pins).encode()
    with tempfile.TemporaryDirectory() as directory:
        for path in files:
            (Path(directory) / path.name).write_bytes(path.read_bytes())
        lock = tomllib.loads((Path(directory) / 'uv.lock').read_text())
        for package in lock['package']:
            if package['source'] not in ({'editable': '.'}, {'virtual': '.'},
                                         {'registry': 'https://pypi.org/simple'}):
                raise ValueError('自动验证仅支持 PyPI 锁定依赖；其他来源请配置受信任的验证镜像')
        result = subprocess.run([
            'uv', '--no-config', '--offline', 'export', '--locked', '--no-default-groups',
            '--no-emit-project', '--no-header', '--no-annotate', '--no-python-downloads',
        ], cwd=directory, capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError('无法离线导出 Python 运行依赖，请检查 uv.lock 是否与 pyproject.toml 一致')
    # Never pass pip options, direct URLs or local paths from a checkout.
    for line in result.stdout.decode().splitlines():
        if not (re.fullmatch(r'\s+--hash=sha256:[0-9a-f]{64}(?: \\)?', line)
                or re.fullmatch(r'[\w.-]+==[\w.+!-]+(?: ; [\w .\'"<>=!()*,+-]+)? \\', line)):
            raise ValueError('自动验证仅支持带 SHA256 的固定版本 wheel')
    return result.stdout


def prepare_dependencies(project: Path, *, image=None) -> Path | None:
    requirements = locked_requirements(project)
    if not requirements:
        return None
    root = Path.home() / '.cache/component-method/python-deps'
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    client = docker.from_env(timeout=180)
    try:
        if image is None:
            image, _ = _ensure_image(client)
        key = hashlib.sha256(image.encode() + requirements).hexdigest()
        target = root / key
        with FileLock(str(target) + '.lock', timeout=300):
            if target.is_dir():
                progress(f'[依赖] 复用 Python 运行环境 {key[:12]}')
                return target
            with tempfile.TemporaryDirectory(dir=root) as directory, execution_slot('[依赖] 安装锁定的 Python wheel'):
                manifest = Path(directory) / 'requirements.txt'
                manifest.write_bytes(requirements)
                packages = Path(directory) / 'packages'
                packages.mkdir()
                client.containers.run(
                    image, ['python', '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check',
                            'install', '--only-binary=:all:', '--require-hashes', '--no-deps',
                            '--no-cache-dir', '--no-compile', '--target=/packages', '-r', '/requirements.txt'],
                    volumes={str(manifest): {'bind': '/requirements.txt', 'mode': 'ro'},
                             str(packages): {'bind': '/packages', 'mode': 'rw'}},
                    user=f'{os.getuid()}:{os.getgid()}', read_only=True, remove=True,
                    tmpfs={'/tmp': 'rw,nosuid,size=512m'}, cap_drop=['ALL'],
                    security_opt=['no-new-privileges:true'], mem_limit='1g', pids_limit=128,
                )
                packages.rename(target)
        return target
    finally:
        client.close()
