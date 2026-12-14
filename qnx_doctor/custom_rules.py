"""User-defined rules from a YAML file (``--rules FILE``).

QNX Doctor stays standard-library only, so this module contains a small,
strict parser for the subset of YAML the rule format needs -- it is NOT a
general YAML parser, and anything outside the subset is a clear error
(exit 2), never a silent guess:

    # qnx-doctor.yaml
    disable: [M9]              # optional: built-in rules to skip
    rules:
      - id: X1                 # required, must not collide with a built-in
        severity: Medium       # High | Medium | Low (default Medium)
        pattern: '\\bgets\\s*\\('   # required regex, matched on
                                   # comment-stripped C/C++ source
        absent: '\\bfgets\\s*\\('   # optional: only fire when this regex
                                   # does NOT appear in the same file
        files: '*.c'           # optional glob on the relative path
        message: 'gets() is banned in this codebase.'
        explanation: 'Why this matters, in your project's terms.'
        suggestion: 'Use fgets() with a bounded buffer.'

Scalars may be plain, 'single-quoted' (literal, '' escapes a quote) or
"double-quoted" (backslash escapes). ``disable`` also accepts a block list.
Comments (# ...) and blank lines are ignored. Tabs are rejected.

If no ``--rules`` is given, ``qnx-doctor.yaml`` (or ``.qnx-doctor.yaml``)
in the project root is loaded automatically when present.

Custom rules are matched per file against the comment-stripped source, so
a pattern cannot fire inside a comment, and line numbers match the
original file. Every match is a finding, unless ``absent`` matches
somewhere in the same file (the "must be paired with" shape, e.g.
ConnectAttach without ConnectDetach).
"""

from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field

from .findings import RULE_INFO, SEVERITIES, Finding

AUTO_NAMES = ("qnx-doctor.yaml", ".qnx-doctor.yaml")
_RULE_KEYS = {"id", "severity", "pattern", "absent", "files",
              "message", "explanation", "suggestion"}


class RulesError(Exception):
    """A rules file that cannot be used; the CLI reports it and exits 2."""


@dataclass
class CustomRule:
    rule: str
    severity: str
    pattern: re.Pattern
    absent: re.Pattern | None
    files: str | None
    message: str
    explanation: str
    suggestion: str


@dataclass
class RuleConfig:
    disable: set = field(default_factory=set)
    rules: list = field(default_factory=list)  # list[CustomRule]


# ------------------------------------------------------------- YAML subset

def _strip_comment(line: str) -> str:
    """Drop a trailing # comment that is outside quotes."""
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote == "'":
            if ch == "'":
                if line[i + 1:i + 2] == "'":
                    i += 1
                else:
                    quote = None
        elif quote == '"':
            if ch == "\\":
                i += 1
            elif ch == '"':
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
        i += 1
    return line.rstrip()


def _scalar(raw: str, where: str) -> str:
    raw = raw.strip()
    if raw.startswith("'"):
        if len(raw) < 2 or not raw.endswith("'"):
            raise RulesError("%s: unterminated single-quoted string" % where)
        return raw[1:-1].replace("''", "'")
    if raw.startswith('"'):
        if len(raw) < 2 or not raw.endswith('"'):
            raise RulesError("%s: unterminated double-quoted string" % where)
        try:
            return bytes(raw[1:-1], "utf-8").decode("unicode_escape")
        except (UnicodeDecodeError, ValueError) as exc:
            raise RulesError("%s: bad escape in string (%s)" % (where, exc))
    return raw


def _inline_list(raw: str, where: str) -> list:
    raw = raw.strip()
    if not (raw.startswith("[") and raw.endswith("]")):
        raise RulesError("%s: expected an inline list like [M9, T2]" % where)
    inner = raw[1:-1].strip()
    if not inner:
        return []
    return [_scalar(part, where) for part in inner.split(",")]


def parse_rules_text(text: str, source: str = "<rules>") -> RuleConfig:
    """Parse the YAML subset above into a RuleConfig (strict)."""
    if "\t" in text:
        raise RulesError("%s: tabs are not allowed; indent with spaces"
                         % source)
    cfg = RuleConfig()
    section = None        # None | "disable" | "rules"
    current = None        # dict for the rule being built
    seen_ids = set()

    def finish_rule():
        nonlocal current
        if current is None:
            return
        where = "%s: rule %s" % (source, current.get("id", "?"))
        for key in ("id", "pattern", "message"):
            if not current.get(key):
                raise RulesError("%s: missing required key %r" % (where, key))
        rid = current["id"]
        if rid in RULE_INFO:
            raise RulesError("%s: id %r collides with a built-in rule"
                             % (where, rid))
        if rid in seen_ids:
            raise RulesError("%s: duplicate rule id %r" % (where, rid))
        seen_ids.add(rid)
        severity = current.get("severity", "Medium")
        if severity not in SEVERITIES:
            raise RulesError("%s: severity must be one of %s, got %r"
                             % (where, "/".join(SEVERITIES), severity))
        try:
            pattern = re.compile(current["pattern"])
            absent = (re.compile(current["absent"])
                      if current.get("absent") else None)
        except re.error as exc:
            raise RulesError("%s: invalid regex (%s)" % (where, exc))
        cfg.rules.append(CustomRule(
            rule=rid, severity=severity, pattern=pattern, absent=absent,
            files=current.get("files") or None,
            message=current["message"],
            explanation=current.get("explanation")
            or "Custom rule %s from %s." % (rid, source),
            suggestion=current.get("suggestion")
            or "See the rule definition in %s." % source))
        current = None

    for lineno, raw_line in enumerate(text.split("\n"), 1):
        line = _strip_comment(raw_line)
        if not line.strip():
            continue
        where = "%s:%d" % (source, lineno)
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()

        if indent == 0:
            finish_rule()
            key, sep, value = stripped.partition(":")
            if not sep:
                raise RulesError("%s: expected 'key:' at top level" % where)
            key, value = key.strip(), value.strip()
            if key == "disable":
                section = "disable"
                if value:
                    cfg.disable.update(
                        _check_disable(_inline_list(value, where), where))
            elif key == "rules":
                if value:
                    raise RulesError("%s: 'rules:' takes a block list, "
                                     "one '- id: ...' per rule" % where)
                section = "rules"
            else:
                raise RulesError("%s: unknown top-level key %r "
                                 "(expected 'disable' or 'rules')"
                                 % (where, key))
            continue

        if section == "disable":
            if not stripped.startswith("- "):
                raise RulesError("%s: expected '- RULE' under 'disable:'"
                                 % where)
            cfg.disable.update(
                _check_disable([_scalar(stripped[2:], where)], where))
            continue

        if section != "rules":
            raise RulesError("%s: indented line outside 'rules:'/'disable:'"
                             % where)
        if stripped.startswith("- "):
            finish_rule()
            current = {}
            stripped = stripped[2:].strip()
            if not stripped:
                continue
        if current is None:
            raise RulesError("%s: expected '- id: ...' to start a rule"
                             % where)
        key, sep, value = stripped.partition(":")
        if not sep:
            raise RulesError("%s: expected 'key: value' in rule" % where)
        key = key.strip()
        if key not in _RULE_KEYS:
            raise RulesError("%s: unknown rule key %r (expected one of %s)"
                             % (where, key, ", ".join(sorted(_RULE_KEYS))))
        if key in current:
            raise RulesError("%s: duplicate key %r in one rule" % (where, key))
        current[key] = _scalar(value, where)
    finish_rule()
    return cfg


def _check_disable(ids, where):
    for rid in ids:
        if rid not in RULE_INFO:
            raise RulesError("%s: cannot disable unknown rule %r "
                             "(built-ins: %s)"
                             % (where, rid, ", ".join(sorted(RULE_INFO))))
    return ids


def load_rules(path: str) -> RuleConfig:
    try:
        with open(path, "r") as fh:
            text = fh.read()
    except OSError as exc:
        raise RulesError("cannot read rules file %s (%s)" % (path, exc))
    return parse_rules_text(text, source=path)


def discover_rules(target: str):
    """Return the auto-discovered rules path in the project root, or None."""
    for name in AUTO_NAMES:
        path = os.path.join(target, name)
        if os.path.isfile(path):
            return path
    return None


# ---------------------------------------------------------------- matching

def run_custom_rules(proj, rules) -> list:
    findings = []
    for rule in rules:
        for cf in proj.c_files:
            if rule.files and not (
                    fnmatch.fnmatch(cf.rel, rule.files)
                    or fnmatch.fnmatch(os.path.basename(cf.rel), rule.files)):
                continue
            if rule.absent and rule.absent.search(cf.text):
                continue
            for m in rule.pattern.finditer(cf.text):
                line = cf.text.count("\n", 0, m.start()) + 1
                findings.append(Finding(
                    rule=rule.rule, severity=rule.severity, file=cf.rel,
                    line=line, message=rule.message,
                    explanation=rule.explanation,
                    suggestion=rule.suggestion))
    return findings


_SUPPRESS_RE = re.compile(
    r"qnx-doctor:\s*ignore(?:\s+([A-Za-z][\w-]*))?")


def apply_suppressions(proj, findings) -> list:
    """Drop findings suppressed by a ``qnx-doctor: ignore [RULE]`` comment.

    The comment may sit on the finding's own line or the line above it.
    With no rule id it suppresses every rule on that line. Suppression is
    read from the original (unstripped) source lines.
    """
    by_rel = {cf.rel: cf for cf in proj.c_files}
    kept = []
    for f in findings:
        cf = by_rel.get(f.file)
        suppressed = False
        if cf is not None:
            for ln in (f.line, f.line - 1):
                if 1 <= ln <= len(cf.lines):
                    for m in _SUPPRESS_RE.finditer(cf.lines[ln - 1]):
                        if m.group(1) is None or m.group(1) == f.rule:
                            suppressed = True
        if not suppressed:
            kept.append(f)
    return kept
