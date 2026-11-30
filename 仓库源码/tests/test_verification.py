import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from app.check import check, quick_check
from app.parallel import ScopedAgent, snapshot
from app.review_engine import analyze, classify, parse_patch, review_changes
from app.review_eval import evaluate
from app.verification import ROOT, write_report
from skills_runtime import SkillCatalog

TEST_TEMP_ROOT = ROOT / "build" / "test-temporary"
TEST_TEMP_ROOT.mkdir(parents=True, exist_ok=True)


def temporary_directory():
    return tempfile.TemporaryDirectory(dir=TEST_TEMP_ROOT)


def change(source, added=None, path="service.py"):
    return {"path": path, "source": source,
            "added": list(range(1, len(source.splitlines()) + 1)) if added is None else added}


class ReviewTests(unittest.TestCase):
    def test_fixed_exam_contains_clean_controls(self):
        report = evaluate()
        self.assertGreaterEqual(report["known_bugs"], 10)
        self.assertTrue(any(not c["bugs"] for c in report["cases"]))
        self.assertTrue(report["passed"], report)

    def test_only_changed_lines(self):
        source = "def old(x):\n    return eval(x)\n\nNEW = 1\n"
        self.assertEqual(analyze(change(source, [4])), [])
        self.assertEqual(analyze(change(source, [2]))[0]["rule"], "dynamic-code")

    def test_aliases_do_not_hide_shell_risk(self):
        findings = analyze(change("import subprocess as sp\nsp.run(user, shell=True)\n"))
        self.assertIn("shell-true", [f["rule"] for f in findings])

    def test_safe_yaml_and_timeouts(self):
        source = "import yaml\nimport requests\nyaml.load(data, Loader=yaml.SafeLoader)\nrequests.get(url, timeout=5)\n"
        self.assertEqual(analyze(change(source)), [])

    def test_security_not_disabled_for_one_line(self):
        report = review_changes([change("eval(user)\n")])
        self.assertEqual(report["verdict"], "must_change")

    def test_unsupported_and_bad_syntax_do_not_pass(self):
        for item in [change("let a=1", path="a.js"), change("def broken(")]:
            report = review_changes([item])
            self.assertFalse(report["passed"])
            self.assertTrue(report["coverage"]["skipped"])

    def test_stable_cache_and_changed_content(self):
        with temporary_directory() as folder:
            items = [change("eval(user)\n")]
            first = review_changes(items, folder)
            second = review_changes(items, folder)
            self.assertEqual(first["findings"], second["findings"])
            self.assertEqual(second["coverage"]["cache_hits"], 1)
            third = review_changes([change("VALUE = 1\n")], folder)
            self.assertEqual(third["coverage"]["cache_hits"], 0)
            self.assertEqual(third["findings"], [])

    def test_patch_rejects_escaping_and_empty_binary(self):
        for body in ["+++ b/../../outside.py\n@@ -0,0 +1 @@\n+eval(x)", "Binary files differ"]:
            with self.assertRaises(ValueError):
                parse_patch(body)

    def test_multiple_hunks_line_numbers(self):
        patch_text = "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-V = 1\n+V = 2\n@@ -5 +5 @@\n-pass\n+eval(x)\n"
        item = parse_patch(patch_text)[0]
        self.assertEqual(item["added"], [1, 5])
        self.assertEqual(analyze(item)[0]["line"], 5)

    def test_risk_uses_sensitive_paths(self):
        self.assertEqual(classify([change("V=1\n", path="auth/token.py")])[0], "FULL")

    def test_duplicate_findings_are_merged(self):
        report = review_changes([change("eval(x)\n"), change("eval(x)\n")])
        self.assertEqual(len(report["findings"]), 1)

    def test_secrets_are_not_echoed(self):
        secret = "sk-" + "a" * 30
        report = review_changes([change(f"TOKEN = '{secret}'\n")])
        self.assertEqual(report["verdict"], "must_change")
        self.assertNotIn(secret, json.dumps(report))

    def test_cancelled_review_stops(self):
        from shell_runner import Cancelled

        signal = Event()
        signal.set()
        with self.assertRaises(Cancelled):
            review_changes([change("V=1\n")], cancel=signal)


class VerificationTests(unittest.TestCase):
    def test_zero_tests_never_counts_as_pass(self):
        empty = {"stdout": "", "stderr": "Ran 0 tests\nOK", "exit_code": 0, "timed_out": False}
        with temporary_directory() as folder:
            root = Path(folder)
            (root / "main.py").write_text("V = 1\n")
            with patch("app.check.run", return_value=empty):
                self.assertFalse(check(root)["passed"])

    def test_compile_failure_is_real_failure(self):
        with temporary_directory() as folder:
            root = Path(folder)
            (root / "bad.py").write_text("def broken(\n")
            self.assertFalse(quick_check(root)["passed"])

    def test_report_cannot_escape_workspace(self):
        with temporary_directory() as folder:
            with self.assertRaises(ValueError):
                write_report("../report.json", {}, Path(folder))

    def test_scoped_agent_cannot_change_test_or_other_file(self):
        with temporary_directory() as folder:
            agent = ScopedAgent(folder, lambda e: None, Event(), allowed={"a.py", "test_a.py"}, verify=[], resources={})
            for file in ["other.py", "test_a.py", "../a.py"]:
                with self.assertRaises(ValueError):
                    agent.execute("write", {"path": file, "content": "bad"})

    def test_scoped_agent_rejects_arbitrary_shell(self):
        with temporary_directory() as folder:
            agent = ScopedAgent(folder, lambda e: None, Event(), allowed=set(), verify=[], resources={})
            with self.assertRaises(ValueError):
                agent.execute("bash", {"command": "echo unsafe"})

    def test_snapshot_excludes_credentials_and_git(self):
        with temporary_directory() as folder:
            root = Path(folder)
            source, target = root / "source", root / "target"
            source.mkdir()
            target.mkdir()
            for name in ["main.py", ".env", ".env.local", "private.key"]:
                (source / name).write_text("V = 1\n")
            (source / ".git").mkdir()
            (source / ".git" / "config.py").write_text("V=1")
            snapshot(source, target)
            self.assertEqual([p.name for p in target.iterdir()], ["main.py"])

    def test_review_skill_is_discoverable(self):
        self.assertEqual(SkillCatalog().match("代码评审：当前改动"), "review-code")


if __name__ == "__main__":
    unittest.main()
