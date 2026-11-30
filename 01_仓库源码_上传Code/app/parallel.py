"""Two scoped Agent workers, real Git worktrees, red/green tests and merges."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import tempfile
from threading import Barrier, Event
import time

from agent_core import Agent, DEFAULT_MODEL, model_request
from agent_tools import workspace_path
from app.review_engine import git
from app.verification import SKIP, python_command, run, success
from shell_runner import Cancelled

TASKS = (
    {"id": "labels", "file": "parallel_demo/labels.py", "old": "return value.strip()",
     "new": "return ' '.join(value.split())", "source": "def normalize_label(value):\n    return value.strip()\n",
     "import": "from labels import normalize_label", "assert": "self.assertEqual(normalize_label('  a   b  '), 'a b')",
     "prompt": "让 normalize_label 折叠连续空白"},
    {"id": "numbers", "file": "parallel_demo/numeric.py", "old": "return sum(values) / len(values)",
     "new": "return sum(values) / len(values) if values else 0",
     "source": "def average(values):\n    return sum(values) / len(values)\n",
     "import": "from numeric import average", "assert": "self.assertEqual(average([]), 0)",
     "prompt": "让 average 对空列表返回 0"},
)


class ScopedAgent(Agent):
    def __init__(self, *args, allowed, verify, resources, **kwargs):
        super().__init__(*args, **kwargs)
        self.allowed = allowed
        self.verify = verify
        self.resources = resources

    def connect(self, demo_only=False):
        return []

    def tool(self, name, args):
        self.hooks_active = False  # The worker uses its explicit red/green acceptance command.
        return super().tool(name, args)

    def execute(self, name, args):
        if name in {"read", "write", "edit"}:
            path = workspace_path(args.get("path", ""), self.workspace).relative_to(self.workspace).as_posix()
            if path not in self.allowed:
                raise ValueError("并行任务越过允许文件边界")
            if name in {"write", "edit"} and Path(path).name.startswith("test_"):
                raise ValueError("验收测试只读")
        elif name == "bash" and args.get("command") == "verify":
            return run(self.verify, self.workspace, self.cancel, extra_env=self.resources)
        else:
            raise ValueError("工位仅允许作用域内文件和 verify 验收命令")
        return super().execute(name, args)


def snapshot(source, target):
    """Copy source, never credentials, Git hooks, dependencies or old binaries."""
    count = 0
    files = []
    for folder, directories, names in os.walk(source, followlinks=False):
        directories[:] = sorted(n for n in directories if n not in SKIP and not (Path(folder) / n).is_symlink())
        files.extend(Path(folder) / n for n in sorted(names))
    for file in files:
        relative = file.relative_to(source)
        if any(p in SKIP or p.startswith(".env") for p in relative.parts):
            continue
        if any((source / Path(*relative.parts[:i])).is_symlink() for i in range(1, len(relative.parts) + 1)):
            continue
        if not file.is_file() or file.suffix.lower() not in {".py", ".md", ".json", ".toml", ".yml", ".yaml", ".txt", ".ps1", ".cmd"}:
            continue
        if file.stat().st_size > 2_000_000 or file.suffix.lower() in {".pem", ".key"}:
            continue
        count += file.stat().st_size
        if count > 30_000_000:
            raise ValueError("演示源码快照超过 30 MB，请缩小工作区")
        dest = target / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, dest)


def worker(path, task, barrier, cancel, emit, key, model):
    start = time.monotonic()
    events = []
    resources = path / ".mini-cursor" / "resources"
    resources.mkdir(parents=True)
    database = resources / "test.sqlite3"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("create table worker (name text)")
        connection.execute("insert into worker values (?)", (task["id"],))
        connection.commit()
    cache = resources / "cache"
    cache.mkdir()
    with socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        port.listen(1)
        env = {"MINICURSOR_PORT": str(port.getsockname()[1]), "MINICURSOR_DATABASE_URL": str(database), "MINICURSOR_CACHE_DIR": str(cache)}
        test_name = f"parallel_demo/test_{task['id']}.py"
        test_source = (
            f"import os\nfrom pathlib import Path\nimport unittest\n{task['import']}\n\n"
            "class Acceptance(unittest.TestCase):\n"
            f"    def test_behavior(self):\n        {task['assert']}\n\n"
            "    def test_resources(self):\n"
            "        self.assertTrue(Path(os.environ['MINICURSOR_DATABASE_URL']).is_file())\n"
            "        self.assertTrue(Path(os.environ['MINICURSOR_CACHE_DIR']).is_dir())\n"
            "        self.assertGreater(int(os.environ['MINICURSOR_PORT']), 0)\n"
        )
        verify = python_command("unittest", "discover", "-s", "parallel_demo", "-p", f"test_{task['id']}.py", "-v")
        # Fix the acceptance test before dispatch; it must fail on the baseline.
        (path / test_name).write_text(test_source, encoding="utf-8")
        red = run(verify, path, cancel, extra_env=env)
        if success(red):
            raise RuntimeError("失败测试意外通过，任务判据无效")

        def on_event(event):
            item = dict(event, worker=task["id"], elapsed_seconds=round(time.monotonic() - start, 3))
            events.append(item)
            emit(dict(kind="parallel", text=f"{task['id']} / {event['kind']} / {event.get('text', '')[:700]}"))

        turn = 0

        def scripted(payload, supplied_key, signal):
            nonlocal turn
            turn += 1
            calls = (
                ("read", {"path": task["file"]}),
                ("edit", {"path": task["file"], "old": task["old"], "new": task["new"]}),
                ("bash", {"command": "verify"}),
            )
            if turn <= len(calls):
                name, args = calls[turn - 1]
                return {"output": [{"type": "function_call", "name": name, "call_id": f"{task['id']}-{turn}", "arguments": json.dumps(args)}]}
            return {"output": [{"type": "message", "content": [{"type": "output_text", "text": "限定文件修改完成，verify 已执行。"}]}]}

        agent = ScopedAgent(path, on_event, cancel, key=key or "offline-worker", model=model,
                            request=model_request if key else scripted, allow_shell=False,
                            allowed={task["file"], test_name}, verify=verify, resources=env)
        barrier.wait(timeout=20)
        dispatched = time.monotonic()
        agent.run(f"{task['prompt']}。只可改 {task['file']}，先 read 再 edit。测试已固定不可修改。运行 bash command=verify 验收。")
        if (path / test_name).read_text(encoding="utf-8") != test_source:
            raise RuntimeError("智能体修改了验收测试")
        green = run(verify, path, cancel, extra_env=env)
        if not success(green):
            raise RuntimeError("工位测试未通过：" + green["stderr"])
        modified = git(path, "status", "--porcelain", "--untracked-files=all").splitlines()
        changed = [line[3:] for line in modified]
        if set(changed) - {task["file"], test_name}:
            raise ValueError("发现工位作用域外修改：" + repr(changed))
        git(path, "add", "--", task["file"], test_name)
        git(path, "commit", "-qm", task["prompt"])
        return {"id": task["id"], "branch": "parallel/" + task["id"], "worktree": str(path),
                "commit": git(path, "rev-parse", "HEAD").strip(), "files": changed,
                "elapsed_seconds": round(time.monotonic() - start, 3),
                "dispatch_monotonic": dispatched, "finish_monotonic": time.monotonic(),
                "red": red, "tests": green, "resources": env, "events": events, "passed": True}


def inspect_parallel(root, cancel=None, emit=lambda event: None, key="", model=DEFAULT_MODEL):
    root = Path(root).resolve()
    cancel = cancel or Event()
    state = workspace_path(".mini-cursor/parallel-runs", root)
    state.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="run-", dir=state) as folder:
        sandbox = Path(folder).resolve()
        if not sandbox.is_relative_to(state.resolve()):
            raise ValueError("并行目录越界")
        repo = sandbox / "repo"
        repo.mkdir()
        snapshot(root, repo)
        demo = repo / "parallel_demo"
        demo.mkdir(exist_ok=True)
        for task in TASKS:
            (repo / task["file"]).write_text(task["source"], encoding="utf-8")
        # Do not inherit the user's remotes, Git hooks or identity.
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.name", "agent local verification")
        git(repo, "config", "user.email", "verification@localhost")
        with (repo / ".gitignore").open("a", encoding="utf-8") as file:
            file.write("\n.mini-cursor/\n__pycache__/\n*.pyc\n")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "Source snapshot for isolated verification")
        baseline = git(repo, "rev-parse", "HEAD").strip()
        worktrees = [sandbox / ("wt-" + task["id"]) for task in TASKS]
        try:
            for path, task in zip(worktrees, TASKS):
                git(repo, "worktree", "add", "-q", "-b", "parallel/" + task["id"], str(path))
            listing = git(repo, "worktree", "list", "--porcelain")
            emit({"kind": "parallel", "text": "两个 worktree 已创建，即将同时运行两个有文件边界的 Agent。"})
            barrier = Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(worker, path, task, barrier, cancel, emit, key, model) for path, task in zip(worktrees, TASKS)]
                try:
                    workers = [future.result() for future in futures]
                except BaseException:
                    cancel.set()
                    barrier.abort()
                    raise
            merges, conflicts = [], []
            for item in workers:
                try:
                    git(repo, "merge", "--no-ff", "--no-edit", item["branch"], cancel=cancel)
                    merges.append({"branch": item["branch"], "merged": True})
                except RuntimeError as error:
                    paths = git(repo, "diff", "--name-only", "--diff-filter=U").splitlines()
                    conflicts.extend(paths)
                    git(repo, "merge", "--abort")
                    merges.append({"branch": item["branch"], "merged": False, "reason": str(error)})
            integrated = run(python_command("app.check"), repo, cancel)
            both_tests = run(python_command("unittest", "discover", "-s", "parallel_demo", "-v"), repo, cancel,
                             extra_env=workers[0]["resources"])
            overlap = max(0, min(w["finish_monotonic"] for w in workers) - max(w["dispatch_monotonic"] for w in workers))
            for item in workers:
                item.pop("dispatch_monotonic")
                item.pop("finish_monotonic")
            report = {"schema_version": "1.5", "mode": "live-model" if key else "offline-scripted-agent",
                      "scope": "当前源码快照的独立 Git 仓库；不修改原工作区或推送远程",
                      "baseline_commit": baseline, "worktree_listing": listing,
                      "workers": workers, "merges": merges, "conflict_files": conflicts,
                      "conflict_reason": "任务的实现文件和测试文件互不重叠" if not conflicts else "分支修改重叠，见 conflict_files",
                      "integration_tests": integrated, "combined_acceptance_tests": both_tests,
                      "overlap_seconds": round(overlap, 3), "elapsed_seconds": round(time.monotonic() - start, 3),
                      "passed": all(m["merged"] for m in merges) and success(integrated) and success(both_tests) and overlap > 0,
                      "cleanup": "工位与临时 Git 仓库在报告返回前回收；提交哈希用于本次运行证据"}
        finally:
            for path in worktrees:
                if path.exists() and path.resolve().is_relative_to(sandbox):
                    git(repo, "worktree", "remove", "--force", str(path))
        return report
