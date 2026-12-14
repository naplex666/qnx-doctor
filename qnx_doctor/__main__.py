"""CLI entry point: python3 -m qnx_doctor <project-dir> [--json] [--html FILE]
[--rules FILE] [--list-rules]"""

from __future__ import annotations

import argparse
import os
import sys

from .custom_rules import (RulesError, apply_suppressions, discover_rules,
                           load_rules, run_custom_rules)
from .findings import RULES, VERSION
from .report import render_html, render_json, render_text
from .rules import run_all_checks
from .scanner import scan_project

_SEV_RANK = {"High": 0, "Medium": 1, "Low": 2}


def _list_rules() -> str:
    lines = ["QNX Doctor %s — 18 built-in checks" % VERSION, ""]
    for r in RULES:
        lines.append("%-3s %-6s %-18s %s" % (r.rule, r.severity,
                                             r.category, r.title))
    lines.append("")
    lines.append("Add your own with --rules FILE (or qnx-doctor.yaml in the "
                 "project root);")
    lines.append("disable built-ins there with 'disable: [M9]'. Suppress one "
                 "finding with")
    lines.append("a 'qnx-doctor: ignore RULE' comment on its line or the "
                 "line above.")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="qnx-doctor",
        description="Static analyzer + build-health checker for QNX 8.0 "
                    "projects (host tool, Linux).")
    parser.add_argument("target", nargs="?",
                        help="directory of the QNX project to scan")
    parser.add_argument("--json", action="store_true",
                        help="print findings as JSON")
    parser.add_argument("--html", metavar="FILE",
                        help="also write a self-contained HTML report to FILE")
    parser.add_argument("--rules", metavar="FILE",
                        help="YAML file with custom rules / disabled "
                             "built-ins (default: qnx-doctor.yaml in the "
                             "project root, if present)")
    parser.add_argument("--list-rules", action="store_true",
                        help="list the 18 built-in checks and exit")
    parser.add_argument("--version", action="version",
                        version="qnx-doctor " + VERSION)
    args = parser.parse_args(argv)

    if args.list_rules:
        print(_list_rules(), end="")
        return 0
    if not args.target:
        parser.print_usage(sys.stderr)
        print("qnx-doctor: error: a project directory is required",
              file=sys.stderr)
        return 2
    if not os.path.isdir(args.target):
        print("qnx-doctor: error: not a directory: %s" % args.target,
              file=sys.stderr)
        return 2

    rules_path = args.rules or discover_rules(args.target)
    config = None
    if rules_path:
        try:
            config = load_rules(rules_path)
        except RulesError as exc:
            print("qnx-doctor: error: %s" % exc, file=sys.stderr)
            return 2

    proj = scan_project(args.target)
    findings = run_all_checks(proj, disable=config.disable if config else ())
    if config and config.rules:
        findings.extend(run_custom_rules(proj, config.rules))
    findings = apply_suppressions(proj, findings)
    findings.sort(key=lambda f: (_SEV_RANK.get(f.severity, 3), f.rule,
                                 f.file, f.line))

    if args.json:
        print(render_json(findings, os.path.abspath(args.target)), end="")
    else:
        print(render_text(findings, os.path.abspath(args.target)), end="")

    if args.html:
        with open(args.html, "w") as fh:
            fh.write(render_html(findings, os.path.abspath(args.target)))
        # stderr, so --json output on stdout stays parseable
        print("HTML report written to %s" % args.html, file=sys.stderr)

    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
