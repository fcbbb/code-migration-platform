"""Workspace paths are resolved per invocation, never from the process cwd."""
from dataclasses import dataclass
import os
from pathlib import Path

from component_method.runtime_paths import REPOSITORY_ROOT


def external_directory(path: Path) -> Path:
    root = path.expanduser().resolve()
    if root.is_relative_to(REPOSITORY_ROOT) or REPOSITORY_ROOT.is_relative_to(root):
        raise ValueError(f'工作区与系统仓库不能重叠：{root}')
    return root


def workspace_home() -> Path:
    return external_directory(Path(os.environ.get('COMPONENT_WORKSPACES_ROOT', REPOSITORY_ROOT.parent / 'workspaces')))


def default_run_root() -> Path:
    configured = os.environ.get('COMPONENT_METHOD_RUN_ROOT')
    return external_directory(Path(configured) if configured else workspace_home() / 'default' / '.agent')


@dataclass(frozen=True)
class WorkspaceContext:
    root: Path

    def __post_init__(self):
        root = external_directory(self.root)
        if not root.is_dir() or workspace_home().is_relative_to(root):
            raise ValueError('请选择具体工作区目录，而不是工作区集合')
        object.__setattr__(self, 'root', root)

    def path(self, *parts: str) -> Path:
        path = self.root
        for part in parts:
            if part in ('', '.', '..') or '/' in part or '\\' in part:
                raise ValueError('工作区目录名无效')
            path /= part
            if path.is_symlink():
                raise ValueError(f'工作区不支持符号链接：{path}')
        return path

    def project(self, name: str) -> Path:
        if name == '.':
            return self.root
        if not name or name == '..' or '/' in name or '\\' in name:
            raise ValueError('项目名必须是 projects 下的直接子目录名')
        project = self.path('projects', name)
        if not project.is_dir():
            raise ValueError(f'工作区项目不存在：{name}')
        return project

    @property
    def tasks(self) -> Path:
        return self.path('.agent', 'tasks')

    def scan_excludes(self, source: Path) -> list[str]:
        excluded = ['.agent/**']
        if source == self.root:
            excluded.extend(['libraries/general/**', 'libraries/migration/**', 'results/migrations/**',
                             'reports/migrations/**', 'migrations/**'])
        return excluded
