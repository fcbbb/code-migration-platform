"""Bound concurrent component agents and smoke containers across local processes."""
from contextlib import contextmanager
import fcntl
from functools import wraps
import os
from pathlib import Path
import threading
import time


_output_lock = threading.Lock()


def progress(message):
    if os.environ.get("COMPONENT_JOB_PROGRESS") == "1":
        with _output_lock:
            print(message, flush=True)


def limit(name, default=3):
    value = int(os.environ.get(name, default))
    if value < 1:
        raise ValueError(f"{name} must be positive")
    return value


@contextmanager
def execution_slot(label):
    # A separate open file description per acquisition also excludes sibling
    # threads. Never unlink the lock files: waiters must see the same inode.
    directory = Path.home() / ".cache/component-method/slots"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    slots = limit("COMPONENT_MAX_ACTIVE_AGENTS")
    waiting = False
    while True:
        for index in range(slots):
            with (directory / str(index)).open("a") as handle:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                progress(f"{label} 开始")
                try:
                    yield
                except BaseException:
                    progress(f"{label} 异常退出")
                    raise
                else:
                    progress(f"{label} 结束")
                return
        if not waiting:
            progress(f"{label} 等待全局执行槽")
            waiting = True
        time.sleep(0.1)


def scheduled_agent(run):
    @wraps(run)
    def wrapped(self, **kwargs):
        role = kwargs.get("agent_role", "extraction")
        location = kwargs["output_dir"]
        build = next((p for p in location.parents if p.name == "build"), location.parent)
        with execution_slot(f"[Agent:{role}] {location.relative_to(build)}"):
            return run(self, **kwargs)
    return wrapped
