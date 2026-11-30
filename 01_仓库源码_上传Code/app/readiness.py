"""Evidence-based local readiness rubric. Not a Factory certification."""
from pathlib import Path

from app.check import check
from app.verification import ROOT


def inspect_readiness(root=ROOT, cancel=None):
    root = Path(root).resolve()
    checks = check(root, cancel=cancel)

    def contains(name, words):
        file = root / name
        return file.is_file() and all(word in file.read_text(encoding="utf-8-sig") for word in words)

    evidence = {
        "syntax_lint": checks["quick"]["passed"],
        "build_entry": contains("build.ps1", ["PyInstaller", "1.5.0"]),
        "tests": checks["passed"],
        "docs": contains("AGENTS.md", ["python -m app.check", "readiness", "review"]),
        "environment": contains(".env.example", ["DEEPSEEK_API_KEY", "MINICURSOR_GIT"]),
        "observability": contains("app/parallel.py", ["events", "elapsed_seconds"]) and contains("app/cli.py", ["print_json"]),
        "security": not any(p["rule"] == "literal-secret" for p in checks["quick"]["problems"]),
        "task_discovery": contains("docs/v1.5.md", ["D", "E", "F"]),
        "product_experiments": contains("app/review_eval.py", ["recall", "false_positives"]),
        "hook": contains(".githooks/pre-commit", ["app.check", "--quick"]),
        "ci": contains(".github/workflows/check.yml", ["app.check"]),
        "baseline": checks["checks"]["baseline"]["passed"],
    }
    pillars = [
        ("style", "样式与校验", ["syntax_lint", "hook"]),
        ("build", "构建系统", ["build_entry", "baseline"]),
        ("testing", "测试", ["tests", "baseline"]),
        ("documentation", "文档", ["docs", "task_discovery"]),
        ("environment", "开发环境", ["environment", "baseline"]),
        ("observability", "可观测性", ["observability", "tests"]),
        ("security", "安全", ["security", "syntax_lint"]),
        ("task_discovery", "任务发现", ["task_discovery", "docs"]),
        ("product", "产品与实验", ["product_experiments", "tests"]),
    ]
    levels = {
        "L1": [evidence[k] for k in ["baseline", "syntax_lint", "environment", "build_entry", "tests"]],
        "L2": [evidence[k] for k in ["docs", "environment", "task_discovery", "observability", "product_experiments"]],
        "L3": [checks["passed"], evidence["hook"], evidence["ci"], evidence["security"], evidence["tests"]],
        # These require operational evidence beyond a local source checkout.
        "L4": [checks["elapsed_seconds"] < 60, False, False, False, evidence["observability"]],
        "L5": [False, False, False, False, False],
    }
    level = "L0"
    unlocked = True
    level_results = []
    for name, criteria in levels.items():
        ratio = sum(criteria) / len(criteria)
        unlocked = unlocked and ratio >= 0.8
        if unlocked:
            level = name
        level_results.append({"level": name, "criteria": criteria, "ratio": ratio, "unlocked": unlocked})
    scores = [{"id": key, "name": label, "score": round(100 * sum(evidence[k] for k in items) / len(items)),
               "evidence": {k: evidence[k] for k in items}} for key, label, items in pillars]
    improvements = [f"补齐「{s['name']}」未通过的检查" for s in scores if s["score"] < 100]
    improvements += ["在托管仓库实际启用 CI 必需状态检查及合并保护", "积累长任务稳定性、超时恢复与性能基线", "补充团队历史 PR、人工漏报与误报反馈"]
    return {"schema_version": "1.5", "rubric": "课程本地可执行判据 v1；非官方认证",
            "level": level, "pillars": scores, "levels": level_results,
            "one_command_tests": checks["passed"], "test_command": "python -m app.check",
            "top_three_improvements": improvements[:3], "checks": checks,
            "limitations": ["CI 配置存在不代表远程分支保护已启用", "构建入口检查不等同于本机已打包成功"],
            "passed": int(level[1:]) >= 3 and checks["passed"]}
