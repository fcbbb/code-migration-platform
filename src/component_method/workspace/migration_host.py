"""Run trusted migrations with the web service's local tools, not its credentials."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
from tempfile import TemporaryFile

from component_method.languages.contracts import ProcessResult


_TOOL_VARS = (
    'JAVA_HOME', 'JDK_HOME', 'CUDA_HOME', 'CUDA_PATH', 'MUSA_HOME', 'MUSA_PATH',
    'LD_LIBRARY_PATH', 'DYLD_LIBRARY_PATH', 'LIBRARY_PATH', 'CPATH', 'CMAKE_PREFIX_PATH',
    'PKG_CONFIG_PATH', 'CC', 'CXX', 'VIRTUAL_ENV', 'CONDA_PREFIX', 'SDKROOT',
)


def environment(project: Path, work: Path, scratch: Path) -> dict[str, str]:
    if os.getuid() == 0 or os.getgid() == 0:
        raise RuntimeError('宿主机迁移需要非 root 用户和用户组')
    home = scratch / 'home'
    temp = scratch / 'tmp'
    for folder in (home, temp):
        folder.mkdir(exist_ok=True, parents=True)
    env = {key: os.environ[key] for key in _TOOL_VARS if os.environ.get(key)}
    paths = [p for p in os.get_exec_path() if os.path.isabs(p)]
    venv = project / '.venv'
    if (venv / 'bin/python').is_file():
        paths.insert(0, str(venv / 'bin'))
        env['VIRTUAL_ENV'] = str(venv)
        env.pop('CONDA_PREFIX', None)
    # Never inherit the controller's PYTHONPATH or import the original checkout first.
    env.update(PATH=os.pathsep.join(paths), HOME=str(home), TMPDIR=str(temp),
               LANG='C.UTF-8', PAGER='cat', PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
               PYTHONPATH=os.pathsep.join((str(work / 'src'), str(work))))
    return env


def validate_host(project: Path, check: Path, command: str, timeout: int = 300):
    work = check / 'build'
    env = environment(project, work, check)
    timed_out = False
    with TemporaryFile() as stdout, TemporaryFile() as stderr:
        process = subprocess.Popen(['/bin/bash', '--noprofile', '--norc', '-ec', command],
                                   cwd=work, env=env, stdin=subprocess.DEVNULL,
                                   stdout=stdout, stderr=stderr, start_new_session=True)
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()

        def log(stream):
            size = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, size - 200_000))
            return stream.read(200_000).decode(errors='replace')

        result = ProcessResult(process.returncode, log(stdout), log(stderr), timed_out)
    return result, {'backend': 'host', 'python': shutil.which('python', path=env['PATH'])}
