"""Select and preflight the offline validation environment before model work."""
import hashlib
import io
import shutil
from pathlib import Path

import docker
from filelock import FileLock

from component_method.component_build.contracts import RepositoryContext
from component_method.component_build.scheduling import execution_slot, progress
from component_method.languages.registry import default_registry, discover_build_files
from component_method.task_execution.runtime_support.build_helpers import _ensure_image


TOOLCHAIN = '''FROM {base}
USER root
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    g++ binutils clang cmake make meson ninja-build pkg-config default-jdk-headless maven gradle \
    && rm -rf /var/lib/apt/lists/*
USER 10001:10001
'''


def default_image(client, languages):
    cache = Path.home() / '.cache/component-method'
    cache.mkdir(parents=True, exist_ok=True)
    with FileLock(str(cache / 'base-build.lock'), timeout=1200):
        base, _ = _ensure_image(client)
    if not languages.intersection({'cpp', 'java'}):
        return base
    with FileLock(str(cache / 'runtime-build.lock'), timeout=1200):
        recipe = TOOLCHAIN.format(base=base).encode()
        tag = 'component-method/toolchains:' + hashlib.sha256(recipe).hexdigest()[:20]
        try:
            return client.images.get(tag).id
        except docker.errors.ImageNotFound:
            with execution_slot('[环境] 首次构建共享 C/C++、Java 工具链'):
                image, _ = client.images.build(fileobj=io.BytesIO(recipe), tag=tag, rm=True, pull=False)
            return image.id


def local_java_dependencies(project, target):
    # Only copy JARs, never expose the rest of the checkout to smoke tests.
    for name in ('lib', 'libs'):
        folder = project / name
        if not folder.is_dir() or folder.is_symlink():
            continue
        for jar in sorted(folder.glob('*.jar')):
            if jar.is_file() and not jar.is_symlink():
                target.mkdir(exist_ok=True)
                shutil.copyfile(jar, target / f'{name}-{jar.name}')
    return target if target.is_dir() else None


def prepare_runtime(snapshot, project, packets, override=None):
    languages = {packet['language'] for packet in packets}
    registry = default_registry()
    backends = [registry.resolve({'language': name}).single() for name in sorted(languages)]
    client = docker.from_env(timeout=900)
    try:
        image = client.images.get(override).id if override else default_image(client, languages)
        progress(f'[环境] {", ".join(sorted(languages))} 验证镜像 {image[:19]}')
        with execution_slot('[环境] 检查工具链'):
            # Every language uses a Python driver, including custom JDK/C++ images.
            probes = [('python3', '--version')]
            for backend in backends:
                probes.extend(backend.toolchain_probes())
            for argv in dict.fromkeys(probes):
                try:
                    client.containers.run(image, list(argv), entrypoint=[], remove=True, read_only=True,
                                          network_mode='none', cap_drop=['ALL'], tmpfs={'/tmp': 'rw,size=64m'})
                except docker.errors.DockerException as exc:
                    raise RuntimeError(f'验证环境预检失败：{argv[0]}，镜像 {image[:19]}') from exc
    finally:
        client.close()
    metadata = {'build_files': discover_build_files(project, languages)} if project else {}
    if project and 'java' in languages:
        jars = local_java_dependencies(project, snapshot.parent / 'java-deps')
        if jars:
            metadata['java_dependencies'] = str(jars)
    if project and 'python' in languages and not override:
        from .python_dependencies import prepare_dependencies
        dependencies = prepare_dependencies(project, image=image)
        if dependencies:
            metadata['python_dependencies'] = str(dependencies)
    return RepositoryContext(snapshot, runtime_image=image, metadata=metadata)
