"""Project scanning: discover files, strip C comments, extract functions/loops.

Only Python 3 standard library. The parser is intentionally heuristic:
it understands the shapes of real QNX C code (verified against the official
QNX samples in gitlab.com/qnx) and stays conservative — a check that cannot
prove a defect does not fire.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

C_EXTS = {".c", ".h", ".cpp", ".hpp", ".cc", ".hh", ".cxx", ".hxx"}
BUILD_NAMES = {"makefile", "common.mk", "recurse.mk"}
SKIP_DIRS = {".git", "__pycache__", ".svn", "build", "out", "node_modules",
             ".venv", "venv", "target", ".idea", ".vscode"}
SKIP_FILES = {"qnx_doctor"}  # never scan our own tool when run inside its repo


@dataclass
class CFile:
    path: str          # absolute path
    rel: str           # path relative to the project root
    lines: list        # original lines (1-based indexing via lines[i-1])
    clean: list        # comment-stripped lines, same length as lines
    text: str          # clean text joined
    functions: list = field(default_factory=list)  # Function spans


@dataclass
class Function:
    name: str
    start: int         # 1-based first line (signature start)
    end: int           # 1-based last line (closing brace)
    body: str          # clean text of the function body
    body_lines: list   # (lineno, text) for lines inside the body


@dataclass
class Loop:
    kind: str          # 'for' | 'while'
    cond: str
    start: int
    end: int
    body: str


def _strip_comments(text: str) -> str:
    """Remove // and /* */ comments, keeping line numbers intact."""
    out = []
    i, n = 0, len(text)
    in_str = False
    in_char = False
    esc = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if in_char:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == "'":
                in_char = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "'":
            in_char = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            # line comment: blank it out, keep the newline
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("  ")
                i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


_FUNC_RE = re.compile(
    r"""(?mx)
    ^[ \t]*(?:static[ \t]+|inline[ \t]+|extern[ \t]+)?
    (?:[A-Za-z_][\w\s\*]*?)\b
    ([A-Za-z_]\w*)[ \t]*\((?P<args>[^;{}]*)\)\s*
    (?:__attribute__\s*\(\([^)]*\)\)\s*)?
    \{"""
)


def _find_matching_brace(lines: list, start_line: int, start_col: int) -> int:
    """Return 1-based line of the brace matching the '{' at start_line/start_col."""
    depth = 0
    for ln in range(start_line, len(lines) + 1):
        line = lines[ln - 1]
        col0 = start_col if ln == start_line else 0
        for j in range(col0, len(line)):
            c = line[j]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return ln
    return len(lines)


def extract_functions(cfile: CFile) -> list:
    text = "\n".join(cfile.clean)
    funcs = []
    for m in _FUNC_RE.finditer(text):
        name = m.group(1)
        # skip control statements and declarations mistaken for functions
        if name in {"if", "for", "while", "switch", "return", "sizeof",
                    "else", "do", "case"}:
            continue
        brace_pos = text.rfind("{", 0, m.end())
        start_line = text.count("\n", 0, m.start()) + 1
        brace_line = text.count("\n", 0, brace_pos) + 1
        col = brace_pos - (text.rfind("\n", 0, brace_pos) + 1)
        end_line = _find_matching_brace(cfile.clean, brace_line, col)
        body_lines = [(ln, cfile.clean[ln - 1])
                      for ln in range(brace_line, end_line + 1)]
        funcs.append(Function(
            name=name,
            start=start_line,
            end=end_line,
            body="\n".join(l for _, l in body_lines),
            body_lines=body_lines,
        ))
    return funcs


_LOOP_RE = re.compile(r"\b(for|while)\s*\((?P<cond>[^)]*)\)\s*\{")


def extract_loops(cfile: CFile) -> list:
    text = "\n".join(cfile.clean)
    loops = []
    for m in _LOOP_RE.finditer(text):
        brace_pos = text.rfind("{", 0, m.end())
        brace_line = text.count("\n", 0, brace_pos) + 1
        col = brace_pos - (text.rfind("\n", 0, brace_pos) + 1)
        end_line = _find_matching_brace(cfile.clean, brace_line, col)
        start_line = text.count("\n", 0, m.start()) + 1
        loops.append(Loop(
            kind=m.group(1),
            cond=m.group("cond").strip(),
            start=start_line,
            end=end_line,
            body="\n".join(cfile.clean[start_line - 1:end_line]),
        ))
    return loops


def parse_c_file(path: str, rel: str) -> CFile:
    with open(path, "r", errors="replace") as fh:
        raw = fh.read()
    lines = raw.split("\n")
    clean = _strip_comments(raw).split("\n")
    cf = CFile(path=path, rel=rel, lines=lines, clean=clean,
               text="\n".join(clean))
    cf.functions = extract_functions(cf)
    return cf


@dataclass
class Project:
    root: str
    c_files: list = field(default_factory=list)       # list[CFile]
    build_files: list = field(default_factory=list)   # (rel, lines)
    cmake_files: list = field(default_factory=list)   # (rel, lines)
    use_files: list = field(default_factory=list)     # rel paths
    license_files: list = field(default_factory=list)
    other_files: list = field(default_factory=list)

    def c_text(self) -> str:
        return "\n".join(cf.text for cf in self.c_files)

    def has_api(self, name: str) -> bool:
        return re.search(r"\b" + re.escape(name) + r"\b", self.c_text()) is not None


def scan_project(root: str) -> Project:
    root = os.path.abspath(root)
    proj = Project(root=root)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            if "qnx_doctor" in rel.split(os.sep) and "tests" not in rel:
                # do not scan our own source when pointed at our own repo
                if rel.startswith("qnx_doctor"):
                    continue
            ext = os.path.splitext(fn)[1].lower()
            low = fn.lower()
            if ext in C_EXTS:
                try:
                    proj.c_files.append(parse_c_file(full, rel))
                except OSError:
                    continue
            elif low in BUILD_NAMES or low.endswith(".mk"):
                try:
                    with open(full, "r", errors="replace") as fh:
                        # Makefiles: '#' starts a comment.
                        proj.build_files.append((rel, [
                            line.split("#", 1)[0] for line in
                            fh.read().split("\n")]))
                except OSError:
                    continue
            elif low == "cmakelists.txt" or low.endswith(".cmake"):
                try:
                    with open(full, "r", errors="replace") as fh:
                        proj.cmake_files.append((rel, [
                            line.split("#", 1)[0] for line in
                            fh.read().split("\n")]))
                except OSError:
                    continue
            elif ext == ".use":
                proj.use_files.append(rel)
            elif low.startswith("license") or low.startswith("copying") \
                    or low.startswith("licence"):
                proj.license_files.append(rel)
            else:
                proj.other_files.append(rel)
    return proj


def function_at(cfile: CFile, lineno: int):
    """Return the Function containing lineno, or None."""
    for fn in cfile.functions:
        if fn.start <= lineno <= fn.end:
            return fn
    return None


def loop_at(cfile: CFile, lineno: int):
    """Return the innermost Loop containing lineno, or None."""
    best = None
    for lp in extract_loops(cfile):
        if lp.start <= lineno <= lp.end:
            if best is None or (lp.end - lp.start) < (best.end - best.start):
                best = lp
    return best
