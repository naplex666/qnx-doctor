"""CLI entry point: python3 -m qnx_doctor <project-dir> [--json] [--html FILE]"""

from __future__ import annotations

import argparse
import os
import sys

from .findings import VERSION
from .report import render_html, render_json, render_text
from .rules import run_all_checks
from .scanner import scan_project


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
    parser.add_argument("--version", action="version",
                        version="qnx-doctor " + VERSION)
    args = parser.parse_args(argv)

    if not args.target:
        parser.print_usage(sys.stderr)
        print("qnx-doctor: error: a project directory is required",
              file=sys.stderr)
        return 2
    if not os.path.isdir(args.target):
        print("qnx-doctor: error: not a directory: %s" % args.target,
              file=sys.stderr)
        return 2

    proj = scan_project(args.target)
    findings = run_all_checks(proj)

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
