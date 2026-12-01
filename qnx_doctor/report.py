"""Reporters: human-readable text, JSON, and a self-contained HTML report."""

from __future__ import annotations

import html
import json

from .findings import Finding, RULE_INFO, VERSION

SEV_ORDER = {"High": 0, "Medium": 1, "Low": 2}


def summarize(findings):
    by_sev = {"High": 0, "Medium": 0, "Low": 0}
    by_rule = {}
    for f in findings:
        by_sev[f.severity] = by_sev.get(f.severity, 0) + 1
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1
    return {"total": len(findings), "by_severity": by_sev, "by_rule": by_rule}


def render_text(findings, target: str) -> str:
    lines = ["QNX Doctor %s — %s" % (VERSION, target)]
    if not findings:
        lines.append("No findings. The project looks healthy.")
        return "\n".join(lines) + "\n"
    s = summarize(findings)
    lines.append("Findings: %d (High %d, Medium %d, Low %d)" % (
        s["total"], s["by_severity"]["High"], s["by_severity"]["Medium"],
        s["by_severity"]["Low"]))
    lines.append("")
    for f in findings:
        lines.append("%s:%d [%s/%s] %s" % (f.file, f.line, f.rule, f.severity,
                                           f.message))
        lines.append("    Why (QNX): %s" % f.explanation)
        lines.append("    Fix: %s" % f.suggestion)
    return "\n".join(lines) + "\n"


def render_json(findings, target: str) -> str:
    return json.dumps({
        "tool": "qnx-doctor",
        "version": VERSION,
        "target": target,
        "summary": summarize(findings),
        "findings": [f.to_dict() for f in findings],
    }, indent=2) + "\n"


_CSS = """
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:2em auto;max-width:960px;padding:0 1em;color:#1a1a1a;background:#fff}
h1{font-size:1.6em}h2{font-size:1.2em;margin-top:1.6em}
.cards{display:flex;gap:1em;flex-wrap:wrap}.card{border:1px solid #ddd;border-radius:8px;padding:0.8em 1.2em;min-width:110px}
.card b{font-size:1.8em;display:block}.high{color:#b00020}.medium{color:#8a6d00}.low{color:#33691e}
table{border-collapse:collapse;width:100%;font-size:0.92em}th,td{border:1px solid #ddd;padding:0.5em;text-align:left;vertical-align:top}
th{background:#f2f2f2}tr:nth-child(even){background:#fafafa}
.badge{display:inline-block;padding:0.1em 0.5em;border-radius:4px;color:#fff;font-weight:600;font-size:0.85em}
.badge.High{background:#b00020}.badge.Medium{background:#8a6d00}.badge.Low{background:#33691e}
code{background:#f2f2f2;padding:0.1em 0.3em;border-radius:3px}.why{color:#444;font-size:0.92em}.fix{color:#14532d;font-size:0.92em}
footer{color:#777;font-size:0.85em;margin-top:2em}
"""


def render_html(findings, target: str) -> str:
    s = summarize(findings)
    rows = []
    for f in findings:
        info = RULE_INFO.get(f.rule)
        title = (" — " + info.title) if info else ""
        rows.append(
            "<tr><td><span class=\"badge %s\">%s</span></td>"
            "<td><code>%s</code></td><td><code>%s:%d</code></td>"
            "<td><b>%s</b>%s<br><span class=\"why\">%s</span><br>"
            "<span class=\"fix\">Fix: %s</span></td></tr>" % (
                f.severity, f.severity, html.escape(f.rule),
                html.escape(f.file), f.line, html.escape(f.message),
                html.escape(title), html.escape(f.explanation),
                html.escape(f.suggestion)))
    body = "\n".join(rows) if rows else (
        "<tr><td colspan=\"4\">No findings. The project looks healthy.</td></tr>")
    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>QNX Doctor report — %s</title>
<style>%s</style></head><body>
<h1>QNX Doctor report</h1>
<p>Target: <code>%s</code> &middot; QNX Doctor %s &middot; static analysis for QNX 8.0 projects</p>
<div class="cards">
<div class="card"><b>%d</b>findings</div>
<div class="card"><b class="high">%d</b>High</div>
<div class="card"><b class="medium">%d</b>Medium</div>
<div class="card"><b class="low">%d</b>Low</div>
</div>
<h2>Findings</h2>
<table><tr><th>Severity</th><th>Rule</th><th>Location</th><th>Finding</th></tr>
%s
</table>
<footer>QNX Doctor %s — host-side static analyzer for QNX Neutrino 8.0 projects.
Checks: message passing (M1–M9), resource manager (R1–R3), build (B1–B4), real-time (T1–T2).
Findings are explained in QNX terms; a clean run means no finding, not a guarantee.</footer>
</body></html>
""" % (html.escape(target), _CSS, html.escape(target), VERSION,
       s["total"], s["by_severity"]["High"], s["by_severity"]["Medium"],
       s["by_severity"]["Low"], body, VERSION)
