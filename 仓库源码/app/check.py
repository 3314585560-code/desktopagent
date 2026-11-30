"""One command for syntax, whitespace, secret checks and regression tests."""
import argparse
import ast
from pathlib import Path
import re
import time

from app.verification import ROOT, print_json, python_command, run, source_files, success


def quick_check(root):
    problems = []
    files = list(source_files(root))
    for path in files:
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8-sig")
        try:
            ast.parse(text, filename=relative)
        except SyntaxError as error:
            problems.append({"file": relative, "line": error.lineno, "rule": "syntax"})
        for number, line in enumerate(text.splitlines(), 1):
            if line.rstrip() != line or line.startswith("\t"):
                problems.append({"file": relative, "line": number, "rule": "whitespace"})
            if re.search(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{24,}", line):
                problems.append({"file": relative, "line": number, "rule": "literal-secret"})
    return {"passed": bool(files) and not problems, "files": len(files), "problems": problems}


def check(root=ROOT, quick=False, cancel=None):
    root = Path(root).resolve()
    start = time.monotonic()
    report = {"quick": quick_check(root), "checks": {}}
    if not quick:
        for name, module, arguments in (
            ("baseline", "app.selftest", []),
            ("regressions", "unittest", ["discover", "-s", "tests", "-v"]),
        ):
            result = run(python_command(module, *arguments), root, cancel)
            result["passed"] = success(result) and not re.search(r"Ran 0 tests", result["stderr"])
            report["checks"][name] = result
    report["passed"] = report["quick"]["passed"] and all(v["passed"] for v in report["checks"].values())
    report["elapsed_seconds"] = round(time.monotonic() - start, 3)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    args = parser.parse_args()
    report = check(args.workspace, args.quick)
    print_json(report)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
