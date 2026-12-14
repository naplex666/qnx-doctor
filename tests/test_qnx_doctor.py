"""Tests for QNX Doctor (stdlib unittest only).

Run:  python3 -m unittest discover -s tests -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLEAN = os.path.join(ROOT, "tests", "fixtures", "clean")
VULN = os.path.join(ROOT, "tests", "fixtures", "vulnerable")
ALL_RULES = {"M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9",
             "R1", "R2", "R3", "B1", "B2", "B3", "B4", "T1", "T2"}

EXPECTED_COUNTS = {
    "M1": 2, "M2": 2, "M3": 1, "M4": 1, "M5": 1, "M6": 2, "M7": 1,
    "M8": 1, "M9": 1, "R1": 3, "R2": 3, "R3": 1, "B1": 2, "B2": 1,
    "B3": 1, "B4": 1, "T1": 3, "T2": 2,
}


def run_tool(*args):
    cmd = [sys.executable, "-m", "qnx_doctor"] + list(args)
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)


class TestFixtures(unittest.TestCase):
    def test_clean_zero_findings(self):
        r = run_tool(CLEAN)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("No findings", r.stdout)

    def test_vulnerable_all_rules(self):
        r = run_tool(VULN, "--json")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        data = json.loads(r.stdout)
        got = {}
        for f in data["findings"]:
            got[f["rule"]] = got.get(f["rule"], 0) + 1
        self.assertEqual(set(got), ALL_RULES,
                         "missing rules: %s" % (ALL_RULES - set(got)))
        self.assertEqual(got, EXPECTED_COUNTS)
        self.assertEqual(data["summary"]["total"], 29)

    def test_vulnerable_text_output(self):
        r = run_tool(VULN)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Findings: 29", r.stdout)
        for rule in sorted(ALL_RULES):
            self.assertIn("[%s/" % rule, r.stdout)

    def test_html_report(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "report.html")
            r = run_tool(VULN, "--html", out)
            self.assertEqual(r.returncode, 1)
            with open(out) as fh:
                html = fh.read()
            self.assertIn("QNX Doctor report", html)
            self.assertIn("_PULSE_CODE_DISCONNECT", html)
            self.assertNotIn("<script", html)
            self.assertNotIn("<link", html)

    def test_missing_dir(self):
        r = run_tool("/nonexistent/dir")
        self.assertEqual(r.returncode, 2)

    def test_no_args(self):
        r = run_tool()
        self.assertEqual(r.returncode, 2)


class TestRealSamples(unittest.TestCase):
    """Official QNX samples (gitlab.com/qnx) must produce zero findings.

    Skipped automatically when the samples are not checked out locally.
    """

    SAMPLES = ["/tmp/qnx-samples/rpi-mailbox", "/tmp/qnx-samples/rpi-gpio"]

    def test_official_samples_zero_findings(self):
        checked = 0
        for path in self.SAMPLES:
            if not os.path.isdir(path):
                continue
            checked += 1
            r = run_tool(path)
            self.assertEqual(r.returncode, 0,
                             "%s produced findings:\n%s" % (path, r.stdout))
            self.assertIn("No findings", r.stdout)
        if checked == 0:
            self.skipTest("no QNX samples checked out under /tmp/qnx-samples")


if __name__ == "__main__":
    unittest.main()


class TestCustomRules(unittest.TestCase):
    """v1.1.0: YAML custom rules, disable list, suppression comments."""

    def _project(self, td, source, rules=None):
        with open(os.path.join(td, "main.c"), "w") as fh:
            fh.write(source)
        if rules is not None:
            with open(os.path.join(td, "qnx-doctor.yaml"), "w") as fh:
                fh.write(rules)

    def test_custom_rule_fires_not_in_comment(self):
        with tempfile.TemporaryDirectory() as td:
            self._project(td,
                          "/* gets(buf); in a comment must not fire */\n"
                          "int main(void) { char b[8]; gets(b); return 0; }\n",
                          "rules:\n"
                          "  - id: X1\n"
                          "    severity: High\n"
                          "    pattern: '\\bgets\\s*\\('\n"
                          "    message: 'gets() is banned.'\n")
            r = run_tool(td, "--json")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            x1 = [f for f in json.loads(r.stdout)["findings"]
                  if f["rule"] == "X1"]
            self.assertEqual(len(x1), 1)
            self.assertEqual(x1[0]["line"], 2)
            self.assertEqual(x1[0]["severity"], "High")

    def test_absent_and_disable(self):
        with tempfile.TemporaryDirectory() as td:
            self._project(td,
                          "int f(void) { return ConnectAttach(0, 1, 1, 0, 0); }\n",
                          "disable: [B1, B2, B4]\n"
                          "rules:\n"
                          "  - id: X2\n"
                          "    pattern: '\\bConnectAttach\\s*\\('\n"
                          "    absent: '\\bConnectDetach\\s*\\('\n"
                          "    message: 'attach without detach.'\n")
            r = run_tool(td, "--json")
            rules = {f["rule"] for f in json.loads(r.stdout)["findings"]}
            self.assertIn("X2", rules)
            self.assertTrue(rules.isdisjoint({"B1", "B2", "B4"}), rules)

    def test_suppression_comment(self):
        with tempfile.TemporaryDirectory() as td:
            self._project(td,
                          "int main(void) { char b[8];\n"
                          "  // qnx-doctor: ignore X1\n"
                          "  gets(b); return 0; }\n",
                          "disable: [B1, B2, B4]\n"
                          "rules:\n"
                          "  - id: X1\n"
                          "    pattern: '\\bgets\\s*\\('\n"
                          "    message: 'gets() is banned.'\n")
            r = run_tool(td)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("No findings", r.stdout)

    def test_bad_rules_file_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            self._project(td, "int main(void) { return 0; }\n",
                          "rules:\n  - id: M1\n    pattern: 'x'\n"
                          "    message: 'collides with a built-in.'\n")
            r = run_tool(td)
            self.assertEqual(r.returncode, 2)
            self.assertIn("collides with a built-in", r.stderr)

    def test_list_rules(self):
        r = run_tool("--list-rules")
        self.assertEqual(r.returncode, 0)
        for rule in sorted(ALL_RULES):
            self.assertIn(rule, r.stdout)
