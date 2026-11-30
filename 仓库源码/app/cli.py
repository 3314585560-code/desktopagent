"""v1.5 command line entry points, also used by desktop buttons."""
import argparse
import os
from pathlib import Path

from app.readiness import inspect_readiness
from app.review_engine import collect_changes, parse_patch, review_changes
from app.review_eval import evaluate
from app.verification import ROOT, print_json, write_report


def execute(command, root=ROOT, out=None, cancel=None, emit=lambda event: None,
            base="HEAD", diff=None, dataset=None, live=False, key=""):
    root = Path(root).resolve()
    if command == "readiness":
        report = inspect_readiness(root, cancel)
    elif command == "parallel":
        from app.parallel import inspect_parallel

        if live and not key:
            raise ValueError("在线工位需要在 API 设置或 DEEPSEEK_API_KEY 提供密钥")
        report = inspect_parallel(root, cancel, emit, key=key if live else "")
    elif command == "review-eval":
        report = evaluate(dataset, cancel)
    elif command == "review":
        changes = parse_patch(Path(diff).read_text(encoding="utf-8-sig")) if diff else collect_changes(root, base, cancel)
        from agent_tools import workspace_path

        cache = workspace_path(".mini-cursor/review-cache", root)
        report = review_changes(changes, cache, cancel)
    else:
        raise ValueError("未知验收命令")
    path = write_report(out or (command.replace("-eval", "") + "_report.json"), report, root)
    if command.startswith("review"):
        comment = path.with_suffix(".comment.txt")
        comment.write_text(report["summary_comment"] + "\n", encoding="utf-8")
    emit({"kind": "verification", "text": f"{command}：{'通过' if report['passed'] else '未通过'}\n报告：{path}"})
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="agent v1.5：体检、工位、评审")
    parser.add_argument("command", choices=["readiness", "parallel", "review", "review-eval"])
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path)
    parser.add_argument("--base", default="HEAD")
    parser.add_argument("--diff", type=Path, help="评审 UTF-8 unified diff；不执行补丁")
    parser.add_argument("--dataset", type=Path, help="替换固定评审考卷 JSON")
    parser.add_argument("--live", action="store_true", help="并行工位调用现有 DeepSeek 模型，会消耗 API 额度")
    args = parser.parse_args(argv)
    try:
        report = execute(args.command, args.workspace, args.out, base=args.base,
                         diff=args.diff, dataset=args.dataset, live=args.live,
                         key=os.environ.get("DEEPSEEK_API_KEY", ""))
    except (OSError, ValueError, RuntimeError) as error:
        report = {"schema_version": "1.5", "command": args.command, "passed": False, "error": str(error)}
        write_report(args.command.replace("-eval", "") + "_report.json", report, args.workspace)
    print_json(report)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
