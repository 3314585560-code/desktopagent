"""Small, dependency-free helpers shared by the v1.5 commands."""
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event

from agent_tools import workspace_path
from durable import save_json
from shell_runner import run_command

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "__pycache__", "build", "dist", "release", ".mini-cursor", "reports"}


def source_files(root):
    root = Path(root).resolve()
    for folder, directories, names in os.walk(root, followlinks=False):
        directories[:] = sorted(n for n in directories if n not in SKIP and not (Path(folder) / n).is_symlink())
        for name in sorted(names):
            path = Path(folder) / name
            if path.suffix == ".py" and not path.is_symlink():
                yield path


def python_command(module, *args):
    if getattr(sys, "frozen", False):
        return [sys.executable, "--module", module, *args]
    return [sys.executable, "-B", "-m", module, *args]


def run(argv, root, cancel=None, timeout=120, extra_env=None):
    return run_command(subprocess.list2cmdline([str(x) for x in argv]), timeout,
                       workspace=root, cancel=cancel or Event(), argv=[str(x) for x in argv], extra_env=extra_env)


def success(result):
    return result["exit_code"] == 0 and not result["timed_out"]


def write_report(path, report, root=None):
    path = workspace_path(str(path), root) if root else Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    save_json(path, report)
    return path


def print_json(value):
    if sys.stdout is not None and hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print(json.dumps(value, ensure_ascii=False, indent=2))
