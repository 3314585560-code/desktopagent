"""Read-only, deterministic specialist review of changed Python lines."""
import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil

from agent_tools import workspace_path
from app.verification import ROOT, run, success, write_report

VERSION = "review-rules-1.5.0"
SPECIALISTS = ("security", "architecture", "quality", "performance")
RULES = {
    "dynamic-code": ("security", "critical", "外部输入进入动态代码执行，改用明确解析或白名单"),
    "shell-true": ("security", "critical", "shell=True 扩大命令注入风险，使用参数列表并关闭 shell"),
    "sql-concat": ("security", "critical", "SQL 动态拼接进入执行入口，改用绑定参数"),
    "unsafe-deserialize": ("security", "critical", "不安全的反序列化入口，校验来源并使用安全格式"),
    "tls-disabled": ("security", "critical", "请求关闭 TLS 验证，恢复证书验证"),
    "literal-secret": ("security", "critical", "源码包含疑似真实密钥，请移至环境变量并轮换"),
    "mutable-default": ("quality", "warning", "可变默认参数会在多次调用间共享状态，改用 None 初始化"),
    "swallowed-error": ("quality", "warning", "宽泛异常被静默吞掉，限定异常并保留失败信号"),
    "duplicate-key": ("quality", "warning", "字典存在重复常量键，前一个值会被覆盖"),
    "blocking-async": ("performance", "warning", "异步函数调用阻塞 sleep，使用可等待的异步操作"),
    "network-timeout": ("performance", "warning", "网络调用没有显式 timeout，可能长期占用工作线程"),
    "query-in-loop": ("performance", "warning", "循环内逐项执行查询，核对 N+1 并考虑批量查询"),
    "ui-process": ("architecture", "warning", "界面模块直接启动进程，移交执行层并通过事件队列回传"),
}


def git(root, *arguments, cancel=None):
    import os

    executable = os.environ.get("MINICURSOR_GIT") or shutil.which("git")
    if not executable:
        raise ValueError("未找到 Git；请安装 Git 或设置 MINICURSOR_GIT")
    # Prevent a repository's external diff, textconv and hooks from being executed.
    result = run([executable, "-c", "core.hooksPath=", "-c", "core.quotepath=false", *arguments], root, cancel)
    if not success(result):
        raise RuntimeError(result["stderr"] or result["stdout"] or "Git 执行失败")
    if "[输出已截断]" in result["stdout"]:
        raise ValueError("Git 差异超出输出上限，请拆成更小的评审范围")
    return result["stdout"]


def safe_name(raw):
    name = raw.split("\t", 1)[0]
    if name.startswith('"'):
        raise ValueError("请使用 Git core.quotepath=false 导出补丁")
    name = name[2:] if name.startswith(("a/", "b/")) else name
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or ":" in name or not path.parts:
        raise ValueError("补丁包含越界路径")
    return path.as_posix()


def parse_patch(patch, root=None):
    if len(patch) > 2_000_000:
        raise ValueError("补丁超过 2 MB，请拆分评审")
    if "GIT binary patch" in patch or re.search(r"^Binary files .* differ$", patch, re.M):
        raise ValueError("补丁包含尚未支持的二进制变更，请单独人工核对")
    files = {}
    current = None
    line_no = None
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            current = None
            line_no = None
        elif line.startswith("+++ "):
            raw = line[4:]
            if raw == "/dev/null":
                current = None
                continue
            name = safe_name(raw)
            current = files.setdefault(name, {"path": name, "added": [], "lines": {}})
            line_no = None
        elif line.startswith("@@ ") and current is not None:
            match = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            if not match:
                raise ValueError("补丁 hunk 格式无效")
            line_no = int(match[1])
        elif current is not None and line_no is not None:
            if line.startswith(("+", " ")):
                current["lines"][line_no] = line[1:]
                if line.startswith("+"):
                    current["added"].append(line_no)
                line_no += 1
    changes = []
    for name, item in files.items():
        if root:
            file = workspace_path(name, root)
            if file.is_file() and file.stat().st_size <= 2_000_000:
                item["source"] = file.read_text(encoding="utf-8-sig")
        if "source" not in item:
            item["source"] = "\n".join(item["lines"].get(n, "") for n in range(1, max(item["lines"], default=0) + 1)) + "\n"
        item.pop("lines")
        changes.append(item)
    if patch.strip() and not changes and "deleted file mode" not in patch:
        raise ValueError("补丁没有可读取的文本变更（可能是二进制文件）")
    return changes


def collect_changes(root, base="HEAD", cancel=None):
    if not re.fullmatch(r"[A-Za-z0-9_./~^+-]+", base) or base.startswith("-"):
        raise ValueError("base 必须是有效 Git 引用")
    patch = git(root, "diff", "--no-ext-diff", "--no-textconv", "--unified=3", base, "--", cancel=cancel)
    changes = parse_patch(patch, root)
    names = git(root, "ls-files", "--others", "--exclude-standard", cancel=cancel).splitlines()
    for name in names:
        if not name.endswith(".py"):
            continue
        path = workspace_path(name, root)
        if path.is_file() and path.stat().st_size <= 2_000_000:
            source = path.read_text(encoding="utf-8-sig")
            changes.append({"path": name, "source": source, "added": list(range(1, len(source.splitlines()) + 1))})
    return changes


def classify(changes):
    lines = sum(len(c["added"]) for c in changes)
    full = lines > 100 or len(changes) > 50 or any(
        set(PurePosixPath(c["path"]).parts) & {"auth", "crypto"} for c in changes)
    if full:
        return "FULL", SPECIALISTS
    runtime_risk = any(re.search(r"async\s+def|requests\.|\.execute\(|\.query\(", c["source"]) for c in changes)
    if lines <= 10 and len(changes) <= 20 and not runtime_risk:
        return "TRIVIAL", ("quality",)
    return "LITE", ("security", "quality", "performance")


def analyze(change):
    """Build syntax evidence once; each specialist sees only its own findings."""
    source = change["source"]
    tree = ast.parse(source, filename=change["path"])
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            aliases.update((a.asname or a.name, a.name) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            aliases.update((a.asname or a.name, f"{node.module}.{a.name}") for a in node.names)

    def name(node):
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return name(node.value) + "." + node.attr
        return ""

    findings = []

    def add(rule, node):
        line = node.lineno
        if line not in change["added"]:
            return
        category, severity, message = RULES[rule]
        identity = f"{VERSION}:{change['path']}:{line}:{rule}"
        findings.append({"id": hashlib.sha256(identity.encode()).hexdigest()[:16], "rule": rule,
                         "category": category, "severity": severity, "file": change["path"],
                         "line": line, "message": message, "evidence": "AST + 新增行"})

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in [*node.args.defaults, *node.args.kw_defaults]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    add("mutable-default", node)
            if isinstance(node, ast.AsyncFunctionDef):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call) and name(child.func) == "time.sleep":
                        add("blocking-async", child)
        if isinstance(node, ast.ExceptHandler):
            if (node.type is None or name(node.type) in {"Exception", "BaseException"}) and all(isinstance(x, ast.Pass) for x in node.body):
                add("swallowed-error", node)
        if isinstance(node, ast.Dict):
            seen = set()
            for key in node.keys:
                if isinstance(key, ast.Constant):
                    value = (type(key.value).__name__, repr(key.value))
                    if value in seen:
                        add("duplicate-key", node)
                    seen.add(value)
        if isinstance(node, (ast.For, ast.AsyncFor)):
            for child in ast.walk(node):
                if isinstance(child, ast.Call) and name(child.func).endswith((".execute", ".query")):
                    add("query-in-loop", child)
        if not isinstance(node, ast.Call):
            continue
        call = name(node.func)
        keywords = {k.arg: k.value for k in node.keywords}
        if call in {"eval", "exec", "builtins.eval", "builtins.exec"}:
            add("dynamic-code", node)
        if call.startswith(("subprocess.", "asyncio.create_subprocess_shell")):
            if isinstance(keywords.get("shell"), ast.Constant) and keywords["shell"].value is True:
                add("shell-true", node)
            if change["path"].replace("\\", "/").endswith(("/desktop.py", "/ui.py")):
                add("ui-process", node)
        if call.endswith(".execute") and node.args and isinstance(node.args[0], (ast.JoinedStr, ast.BinOp)):
            add("sql-concat", node)
        if call in {"pickle.loads", "pickle.load", "yaml.load"}:
            loader = name(keywords.get("Loader"))
            if call != "yaml.load" or loader not in {"yaml.SafeLoader", "yaml.CSafeLoader"}:
                add("unsafe-deserialize", node)
        if call.startswith("requests.") and call.rsplit(".", 1)[-1] in {"get", "post", "put", "delete", "request", "patch", "head"}:
            if "timeout" not in keywords:
                add("network-timeout", node)
            if isinstance(keywords.get("verify"), ast.Constant) and keywords["verify"].value is False:
                add("tls-disabled", node)
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Constant) and isinstance(child.value, str) and re.search(r"\bsk-[A-Za-z0-9_-]{24,}", child.value):
                add("literal-secret", node)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str) and re.search(r"\bsk-[A-Za-z0-9_-]{24,}", value.value):
                add("literal-secret", node)
    return findings


def judge(findings, skipped):
    unique = {}
    for item in findings:
        # Categories and severity come from the versioned rubric, never free text.
        item = dict(item)
        item["category"], item["severity"], item["message"] = RULES[item["rule"]]
        unique[item["id"]] = item
    items = sorted(unique.values(), key=lambda f: (f["severity"] != "critical", f["file"], f["line"], f["rule"]))
    verdict = "must_change" if skipped or any(f["severity"] == "critical" for f in items) else "suggest_change" if items else "can_merge"
    labels = {"must_change": "必须改", "suggest_change": "建议改", "can_merge": "可以合（限本次静态规则覆盖）"}
    comment = f"代码评审：{labels[verdict]}\n"
    comment += "\n".join(f"- {f['file']}:{f['line']} [{f['severity']}] {f['message']}" for f in items) or "未发现规则覆盖内的问题。"
    if skipped:
        comment += "\n未完成检查：" + "、".join(f"{s['file']}（{s['reason']}）" for s in skipped)
    return items, verdict, comment


def review_changes(changes, cache_dir=None, cancel=None):
    import time

    start = time.monotonic()
    tier, selected = classify(changes)
    # Security runs even for a one-line change; the size tier never disables it.
    selected = tuple(dict.fromkeys(("security", *selected)))
    manifest = {"version": VERSION, "tier": tier, "files": [
        {"path": c["path"], "sha256": hashlib.sha256(c["source"].encode()).hexdigest(), "added": c["added"]} for c in changes]}
    rules_files = sorted((ROOT / "skills" / "review-code").glob("**/*.md"))
    rules_hash = hashlib.sha256(b"".join(p.read_bytes() for p in rules_files)).hexdigest()
    cache = Path(cache_dir) if cache_dir else None
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        write_report(cache / "shared-context.json", manifest)
    findings, skipped, hits = [], [], 0
    for change in changes:
        if cancel and cancel.is_set():
            from shell_runner import Cancelled

            raise Cancelled("评审已停止")
        if not change["path"].endswith(".py"):
            skipped.append({"file": change["path"], "reason": "当前规则只覆盖 Python"})
            continue
        fingerprint = json.dumps([VERSION, rules_hash, selected, change], sort_keys=True).encode()
        key = hashlib.sha256(fingerprint).hexdigest()
        file = cache / (key + ".json") if cache else None
        if file and file.is_file():
            candidates = json.loads(file.read_text(encoding="utf-8"))
            hits += 1
        else:
            try:
                candidates = analyze(change)
            except SyntaxError as error:
                skipped.append({"file": change["path"], "reason": f"语法/补丁上下文不完整，第 {error.lineno} 行"})
                continue
            if file:
                write_report(file, candidates)
        # Each specialist gets an isolated result channel over the same evidence.
        with ThreadPoolExecutor(max_workers=len(selected)) as pool:
            reports = list(pool.map(lambda kind: [f for f in candidates if f["category"] == kind], selected))
        findings.extend(f for report in reports for f in report)
    findings, verdict, comment = judge(findings, skipped)
    return {"schema_version": "1.5", "engine": "offline-static-specialists", "rules_version": VERSION,
            "risk_tier": tier, "specialists": list(selected), "judge": True,
            "findings": findings, "verdict": verdict, "summary_comment": comment,
            "coverage": {"files": len(changes), "skipped": skipped, "cache_hits": hits},
            "elapsed_seconds": round(time.monotonic() - start, 3),
            "limits": "静态规则不等同于大模型语义评审；架构意图、产品取舍和组织上下文需人工核对",
            "passed": verdict != "must_change"}
