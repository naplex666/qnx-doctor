"""Rule implementations for QNX Doctor.

Every rule is calibrated against the official QNX sample projects
(gitlab.com/qnx: rpi-mailbox, rpi-gpio) so that correct, idiomatic QNX code
produces no findings. Where a rule is deliberately scoped narrowly to avoid
false positives on official samples, the scope is documented in the rule's
explanation.

Conventions:
- A "server channel" is a ChannelCreate() whose channel is used with
  MsgReceive/MsgReceivev. A channel created with _NTO_CHF_PRIVATE is treated
  as an intra-process pulse channel (the pattern official samples use for
  MsgReceivePulse) and is out of scope for M3.
- M3 is reported once per file (first offending call site); M4 takes
  precedence over M3 on the same call site.
- T2 applies to direct IPC (name_open / cross-process ConnectAttach). A
  MsgSend() on a file descriptor obtained from open() of a resource-manager
  path is out of scope, matching official sample code.
- R3 only fires when an explicit shutdown path exists; a for(;;) daemon
  loop with no signal handler is correct QNX practice.
- B1 does not require a QNX version string in buildfiles; official samples
  do not pin one there (the version is conveyed by the __QNX__ macro / SDP).
"""

from __future__ import annotations

import re

from .findings import Finding, RULE_INFO
from .scanner import Project, function_at, extract_loops

# ---------------------------------------------------------------- helpers


class Call:
    __slots__ = ("line", "args", "name")

    def __init__(self, line, args, name):
        self.line = line
        self.args = args
        self.name = name


def iter_calls(cf, name):
    """Yield every NAME(...) call site (possibly multi-line args)."""
    pat = re.compile(r"\b" + re.escape(name) + r"\s*\(")
    for m in pat.finditer(cf.text):
        start = m.end() - 1  # index of '('
        depth = 0
        i = start
        while i < len(cf.text):
            c = cf.text[i]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        args = cf.text[start + 1:i]
        line = cf.text.count("\n", 0, m.start()) + 1
        yield Call(line=line, args=args, name=name)


def find_all(cf, pattern):
    """Yield (line, match) for a regex over the clean text."""
    for m in re.finditer(pattern, cf.text):
        yield cf.text.count("\n", 0, m.start()) + 1, m


def split_args(args: str):
    """Split a call argument list on top-level commas."""
    out, depth, cur = [], 0, ""
    for ch in args:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out


def _has_flag(args: str, flag: str) -> bool:
    return re.search(r"\b" + re.escape(flag) + r"\b", args) is not None


def _findings_for(rule, severity, rel, line, message, explanation, suggestion):
    return Finding(rule=rule, severity=severity, file=rel, line=line,
                   message=message, explanation=explanation,
                   suggestion=suggestion)


def _first_arg(args: str) -> str:
    parts = split_args(args)
    return parts[0] if parts else ""


# ------------------------------------------------------------- M: messaging


def check_m1(proj: Project):
    """Server must reply to every message."""
    out = []
    for cf in proj.c_files:
        for fn in cf.functions:
            receives = [c for c in iter_calls(cf, "MsgReceive")
                        if c.line >= fn.start and c.line <= fn.end]
            receives += [c for c in iter_calls(cf, "MsgReceivev")
                         if c.line >= fn.start and c.line <= fn.end]
            if not receives:
                continue
            replies = [c for c in iter_calls(cf, "MsgReply")
                       if c.line >= fn.start and c.line <= fn.end]
            replies += [c for c in iter_calls(cf, "MsgReplyv")
                        if c.line >= fn.start and c.line <= fn.end]
            replies += [c for c in iter_calls(cf, "MsgError")
                        if c.line >= fn.start and c.line <= fn.end]
            if not replies:
                # Reply delegated to another function? (rcvid passed as an
                # argument to a non-reply function, e.g. a dispatcher.)
                delegated = False
                for ln, txt in fn.body_lines:
                    for cm in re.finditer(r"\b([A-Za-z_]\w*)\s*\(([^)]*)\)", txt):
                        callee, cargs = cm.group(1), cm.group(2)
                        if callee in ("if", "for", "while", "switch",
                                      "return", "sizeof", "MsgReply",
                                      "MsgReplyv", "MsgError", "MsgReceive",
                                      "MsgReceivev", "MsgReceivePulse"):
                            continue
                        if "rcvid" in cargs:
                            delegated = True
                            break
                    if delegated:
                        break
                if delegated:
                    continue
                first = min(c.line for c in receives)
                out.append(_findings_for(
                    "M1", "High", cf.rel, first,
                    "Server receives messages but never replies (no MsgReply/MsgReplyv/MsgError in this function).",
                    "QNX Neutrino: 'you must eventually reply to each message to "
                    "allow the sending thread(s) to continue execution'. A client "
                    "that MsgSend()s to this server stays REPLY-blocked forever; "
                    "if the server later dies, the client only then wakes up "
                    "with an error.",
                    "Reply to every received message (MsgReply/MsgReplyv), or "
                    "report the error with MsgError(rcvid, errno)."))
                continue
            # Reply exists: look for exits that skip it inside receive loops.
            for lp in extract_loops(cf):
                if not any(lp.start <= c.line <= lp.end for c in receives):
                    continue
                first_reply = min((c.line for c in replies
                                   if lp.start <= c.line <= lp.end),
                                  default=None)
                if first_reply is None:
                    continue
                for ln, txt in _loop_body_lines(cf, lp):
                    if ln >= first_reply:
                        break
                    m = re.search(r"\b(continue|return)\b", txt)
                    if not m:
                        continue
                    if _guarded_by_rcvid(cf, lp, ln, txt):
                        continue
                    out.append(_findings_for(
                        "M1", "High", cf.rel, ln,
                        "This '%s' skips the MsgReply() for the received message."
                        % m.group(1),
                        "QNX Neutrino: every message must eventually be replied "
                        "to. An early exit before MsgReply() leaves the sending "
                        "client REPLY-blocked forever.",
                        "Reply (MsgReply/MsgError) on every path before 'continue' "
                        "or 'return', or restructure the loop so the reply is "
                        "unconditional."))
    return out


def _loop_body_lines(cf, loop):
    return [(ln, cf.clean[ln - 1]) for ln in range(loop.start, loop.end + 1)]


def _guarded_by_rcvid(cf, loop, lineno, line_text):
    """True if a continue/return is guarded by an rcvid == -1 / rcvid == 0 test.

    rcvid == -1 means MsgReceive failed (nothing to reply to); rcvid == 0
    means a pulse was received (pulses are never replied to). Both are
    legitimate early exits. The guard is found by a forward scan from the
    loop header that tracks the stack of enclosing if-blocks.
    """
    m = re.search(r"\bif\s*\(([^)]*)\)", line_text)
    if m and "rcvid" in m.group(1):
        return True
    # Braceless guard on the immediately preceding non-empty line:
    #   if (rcvid == -1)
    #       continue;
    for ln in range(lineno - 1, loop.start - 1, -1):
        txt = cf.clean[ln - 1].strip()
        if not txt:
            continue
        m2 = re.search(r"\bif\s*\(([^)]*)\)\s*$", txt)
        if m2 and "rcvid" in m2.group(1):
            return True
        break
    # Braced guards: forward scan, stack of enclosing if conditions.
    stack = []  # [depth_inside_block, condition]
    depth = 0
    for ln in range(loop.start, lineno):
        txt = cf.clean[ln - 1]
        for im in re.finditer(r"\bif\s*\(([^)]*)\)", txt):
            stack.append([depth + 1, im.group(1)])
        depth += txt.count("{") - txt.count("}")
        while stack and stack[-1][0] > depth:
            stack.pop()
    return any("rcvid" in cond for _, cond in stack)


def check_m2(proj: Project):
    """ChannelCreate() must be called only once."""
    out = []
    # pthread_create(..., routine, ...) -> routine names
    routine_calls = []  # (cfile, line, routine)
    for cf in proj.c_files:
        for call in iter_calls(cf, "pthread_create"):
            args = split_args(call.args)
            if len(args) >= 3:
                routine_calls.append((cf, call.line, args[2].strip()))
    routine_in_loop = set()
    for cf, line, routine in routine_calls:
        lp = _enclosing_loop(cf, line)
        if lp is not None:
            routine_in_loop.add(routine)
    routine_spawn_count = {}
    for _, _, routine in routine_calls:
        routine_spawn_count[routine] = routine_spawn_count.get(routine, 0) + 1

    for cf in proj.c_files:
        loops = extract_loops(cf)
        for call in iter_calls(cf, "ChannelCreate"):
            # Variant A: ChannelCreate inside a loop body.
            lp = _loop_for_line(loops, call.line)
            if lp is not None:
                out.append(_findings_for(
                    "M2", "High", cf.rel, call.line,
                    "ChannelCreate() inside a loop creates a new channel on every iteration.",
                    "A channel belongs to the process, not to the thread that "
                    "created it. Creating one per iteration leaks channels and "
                    "fragments the server endpoint; QNX docs say a program "
                    "typically calls ChannelCreate() only once.",
                    "Create the channel once (usually in main()) and share the "
                    "chid with all threads."))
                continue
            # Variant B: ChannelCreate inside a thread routine that is spawned
            # in a loop / multiple times, and the channel serves MsgReceive.
            fn = function_at(cf, call.line)
            if fn is None:
                continue
            if fn.name in routine_in_loop or routine_spawn_count.get(fn.name, 0) > 1:
                body = fn.body
                if re.search(r"\bMsgReceive(?!Pulse)\w*\s*\(", body):
                    out.append(_findings_for(
                        "M2", "High", cf.rel, call.line,
                        "ChannelCreate() inside thread routine '%s', which is spawned multiple times."
                        % fn.name,
                        "Each spawned thread creates its own channel, so clients "
                        "attaching to one channel cannot reach the others. QNX "
                        "docs: 'Typically your program calls ChannelCreate() only "
                        "once, and all threads block on that channel.' (A channel "
                        "used only with MsgReceivePulse for per-thread pulses is "
                        "fine and is not flagged.)",
                        "Create one channel in main() and let every server thread "
                        "MsgReceive() on the same chid."))
    return out


def _loop_for_line(loops, lineno):
    best = None
    for lp in loops:
        if lp.start <= lineno <= lp.end:
            if best is None or (lp.end - lp.start) < (best.end - best.start):
                best = lp
    return best


def _enclosing_loop(cf, lineno):
    return _loop_for_line(extract_loops(cf), lineno)


def _file_has_server_receive(cf) -> bool:
    return re.search(r"\bMsgReceive(?!Pulse)\w*\s*\(", cf.text) is not None


def check_m3(proj: Project):
    """Multi-threaded server without _NTO_CHF_UNBLOCK (High)."""
    out = []
    if not any(re.search(r"\bpthread_create\s*\(", cf.text)
               for cf in proj.c_files):
        return out  # single-threaded: messages are serialised, flag not needed
    for cf in proj.c_files:
        if not _file_has_server_receive(cf):
            continue
        for call in iter_calls(cf, "ChannelCreate"):
            if _has_flag(call.args, "_NTO_CHF_UNBLOCK"):
                continue
            if _has_flag(call.args, "_NTO_CHF_FIXED_PRIORITY"):
                continue  # M4 covers this call site
            if _has_flag(call.args, "_NTO_CHF_PRIVATE"):
                continue  # intra-process pulse channel, not a server channel
            out.append(_findings_for(
                "M3", "High", cf.rel, call.line,
                "Multi-threaded server channel created without _NTO_CHF_UNBLOCK.",
                "QNX docs: 'it isn't possible to write a reliable server with "
                "this flag off, except in very special situations'. Without it "
                "the server never learns that a REPLY-blocked client unblocked "
                "(signal/timeout), so it keeps working on a dead request and can "
                "hold resources forever. (The resource-manager library sets this "
                "flag automatically.)",
                "Pass _NTO_CHF_UNBLOCK to ChannelCreate() and handle the "
                "_PULSE_CODE_UNBLOCK pulse (value = rcvid)."))
            break  # once per file
    return out


def check_m4(proj: Project):
    """Priority inheritance disabled."""
    out = []
    for cf in proj.c_files:
        for call in iter_calls(cf, "ChannelCreate"):
            if _has_flag(call.args, "_NTO_CHF_FIXED_PRIORITY"):
                out.append(_findings_for(
                    "M4", "High", cf.rel, call.line,
                    "Channel created with _NTO_CHF_FIXED_PRIORITY: priority inheritance is off.",
                    "By default a QNX receiver inherits the sender's priority, "
                    "which prevents priority inversion. This flag turns that off "
                    "(and, under adaptive partitioning, the receiver no longer "
                    "runs in the sender's partition). Measured on QNX 8.0 "
                    "(ChronoQNX, QNX Global Hackathon 2026): 378-659 priority "
                    "inversions with this flag vs 0 with normal inheritance.",
                    "Remove _NTO_CHF_FIXED_PRIORITY unless you have a measured "
                    "reason; if you keep it, document why priority inversion is "
                    "impossible in your design."))
    return out


def check_m5(proj: Project):
    """Connection/channel leak: ConnectAttach in a loop without detach."""
    out = []
    for cf in proj.c_files:
        loops = extract_loops(cf)
        for call in iter_calls(cf, "ConnectAttach"):
            lp = _loop_for_line(loops, call.line)
            if lp is None:
                continue
            if re.search(r"\bConnectDetach\s*\(", lp.body):
                continue
            out.append(_findings_for(
                "M5", "Medium", cf.rel, call.line,
                "ConnectAttach() inside a loop with no matching ConnectDetach().",
                "Every iteration leaks a connection. Channel, connection and "
                "side-channel IDs share one ID space, so a long-running server "
                "eventually runs out of IDs. (The kernel only cleans up when "
                "the process dies.)",
                "Attach once outside the loop, or call ConnectDetach() on every "
                "path out of the loop body."))
    return out


def check_m6(proj: Project):
    """Disconnect pulse not handled (scoid leak)."""
    out = []
    text = proj.c_text()
    has_disc = "_PULSE_CODE_DISCONNECT" in text
    has_disc_detach = re.search(
        r"\bConnectDetach\s*\([^)]*\bscoid\b", text) is not None
    has_coiddeath = "_PULSE_CODE_COIDDEATH" in text
    has_threaddeath = "_PULSE_CODE_THREADDEATH" in text
    for cf in proj.c_files:
        for call in iter_calls(cf, "ChannelCreate"):
            if _has_flag(call.args, "_NTO_CHF_DISCONNECT") and \
                    not (has_disc and has_disc_detach):
                out.append(_findings_for(
                    "M6", "High", cf.rel, call.line,
                    "Channel requests _NTO_CHF_DISCONNECT but the server never handles _PULSE_CODE_DISCONNECT.",
                    "When all connections from one client process are released, "
                    "the server gets a _PULSE_CODE_DISCONNECT pulse and MUST call "
                    "ConnectDetach(pulse.scoid). 'Failure to do so leaves an "
                    "invalid server connection ID that can't be reused. Over "
                    "time, the server may run out of available IDs.' Real bug: a "
                    "repeatedly relaunched client makes chid rise until fatal.",
                    "In the receive loop, when rcvid == 0 and pulse.code == "
                    "_PULSE_CODE_DISCONNECT, call ConnectDetach(pulse.scoid)."))
            if _has_flag(call.args, "_NTO_CHF_COID_DISCONNECT") and not has_coiddeath:
                out.append(_findings_for(
                    "M6", "Medium", cf.rel, call.line,
                    "Channel requests _NTO_CHF_COID_DISCONNECT but _PULSE_CODE_COIDDEATH is never handled.",
                    "When the server's channel is destroyed the client gets a "
                    "_PULSE_CODE_COIDDEATH pulse (value = coid). Without handling "
                    "it the client keeps sending on a dead connection. Beware "
                    "stale pulses: verify with ConnectServerInfo(), the client "
                    "may already be connected to a new server.",
                    "Handle _PULSE_CODE_COIDDEATH and re-validate the connection "
                    "with ConnectServerInfo() before reusing it."))
            if _has_flag(call.args, "_NTO_CHF_THREAD_DEATH") and not has_threaddeath:
                out.append(_findings_for(
                    "M6", "Low", cf.rel, call.line,
                    "Channel requests _NTO_CHF_THREAD_DEATH but _PULSE_CODE_THREADDEATH is never handled.",
                    "The flag asks the kernel to send a _PULSE_CODE_THREADDEATH "
                    "pulse (value = tid) when a thread dies. Requesting the pulse "
                    "and ignoring it leaves the notification unprocessed.",
                    "Handle _PULSE_CODE_THREADDEATH in the receive loop, or drop "
                    "the flag."))
        for call in iter_calls(cf, "name_attach"):
            if not (has_disc and has_disc_detach):
                out.append(_findings_for(
                    "M6", "High", cf.rel, call.line,
                    "name_attach() enables _NTO_CHF_DISCONNECT + _NTO_CHF_COID_DISCONNECT + _NTO_CHF_UNBLOCK automatically, but _PULSE_CODE_DISCONNECT is never handled.",
                    "name_attach() sets the three flags for you, so the pulses "
                    "WILL arrive — 'you will need to handle the generated pulses "
                    "correctly'. A missing ConnectDetach(pulse.scoid) leaks an "
                    "invalid server connection ID on every client disconnect.",
                    "In the receive loop, when rcvid == 0 and pulse.code == "
                    "_PULSE_CODE_DISCONNECT, call ConnectDetach(pulse.scoid)."))
    return out


def check_m7(proj: Project):
    """name_open() result not checked."""
    out = []
    for cf in proj.c_files:
        for call in iter_calls(cf, "name_open"):
            fn = function_at(cf, call.line)
            checked = False
            # if ((coid = name_open(...)) == -1) or if (name_open(...) == -1)
            line_txt = cf.clean[call.line - 1]
            if re.search(r"\bif\s*\(", line_txt) and "-1" in line_txt:
                checked = True
            if fn is not None:
                # assigned var checked against -1 / < 0 later in the function
                m = re.search(r"([A-Za-z_]\w*)\s*=\s*name_open\s*\(", fn.body)
                if m:
                    var = m.group(1)
                    if re.search(r"\b" + re.escape(var) + r"\s*(==|!=|<|<=|>=)\s*-?1\b",
                                 fn.body) or re.search(
                            r"-1\s*(==|!=)\s*\b" + re.escape(var) + r"\b", fn.body):
                        checked = True
                if re.search(r"\bname_open\s*\([^)]*\)\s*==\s*-1", fn.body):
                    checked = True
            if not checked:
                out.append(_findings_for(
                    "M7", "Medium", cf.rel, call.line,
                    "name_open() return value is never checked for -1.",
                    "name_open() fails (-1) when the server is not registered "
                    "yet (or the global name service is not running). A client "
                    "that MsgSend()s on an unchecked coid fails mysteriously "
                    "instead of reporting 'server not found'.",
                    "Check the result: if ((coid = name_open(...)) == -1) { "
                    "perror(\"name_open\"); ... }"))
    return out


def check_m8(proj: Project):
    """MsgReply() with a negative status."""
    out = []
    for cf in proj.c_files:
        for name in ("MsgReply", "MsgReplyv"):
            for call in iter_calls(cf, name):
                args = split_args(call.args)
                if len(args) >= 2 and re.match(r"-\s*\S", args[1]):
                    out.append(_findings_for(
                        "M8", "Medium", cf.rel, call.line,
                        "MsgReply() called with a negative status (%s)."
                        % args[1].strip(),
                        "MsgSend_r() interprets a negative reply status as an "
                        "errno, so the client thinks the call failed even though "
                        "the server replied successfully.",
                        "Reply with a non-negative status (EOK/0, or a byte "
                        "count); to report an error use MsgError(rcvid, errno) "
                        "instead."))
    return out


def check_m9(proj: Project):
    """Long work after MsgReply() at inherited priority."""
    out = []
    user_funcs = {fn.name for cf in proj.c_files for fn in cf.functions}
    for cf in proj.c_files:
        for lp in extract_loops(cf):
            if not re.search(r"\bMsgReceive(?!Pulse)\w*\s*\(", lp.body):
                continue
            body_lines = _loop_body_lines(cf, lp)
            reply_lines = [ln for ln, txt in body_lines
                           if re.search(r"\bMsgReply\w*\s*\(", txt)]
            if not reply_lines:
                continue
            first_recv_after = None
            for ln, txt in body_lines:
                if not reply_lines or ln <= reply_lines[0]:
                    continue
                if re.search(r"\bMsgReceive(?!Pulse)\w*\s*\(", txt):
                    break
                if re.search(r"\bsleep\s*\(|\busleep\s*\(|\bnanosleep\s*\(|\bdelay\s*\(",
                             txt):
                    out.append(_findings_for(
                        "M9", "Medium", cf.rel, ln,
                        "Sleep/delay after MsgReply() before the next MsgReceive().",
                        "After MsgReply() the server thread keeps the inherited "
                        "priority until it is changed explicitly or another "
                        "client's message arrives. Sleeping at a high inherited "
                        "priority can starve other threads.",
                        "Do the work before replying, or drop the inherited "
                        "priority explicitly (pthread_setschedprio) before the "
                        "slow part."))
                    break
                m = re.search(r"\b([A-Za-z_]\w*)\s*\(", txt)
                if m and m.group(1) in user_funcs:
                    out.append(_findings_for(
                        "M9", "Medium", cf.rel, ln,
                        "Call to '%s()' after MsgReply() before the next MsgReceive()."
                        % m.group(1),
                        "After MsgReply() the server thread keeps the inherited "
                        "priority until it is changed explicitly or another "
                        "client's message arrives. Long work after the reply at "
                        "a high inherited priority can starve other threads.",
                        "Do the work before replying, or drop the inherited "
                        "priority explicitly (pthread_setschedprio) before the "
                        "slow part."))
                    break
    return out


# ------------------------------------------------- R: resource manager


def check_r1(proj: Project):
    """Resource-manager lifecycle incomplete or out of order."""
    out = []
    steps = ["dispatch_create", "iofunc_func_init", "iofunc_attr_init",
             "resmgr_attach", "dispatch_block", "dispatch_handler"]
    present = {s: proj.has_api(s) for s in steps}
    if not (present["resmgr_attach"] or present["dispatch_create"]):
        return out
    anchor = None
    for cf in proj.c_files:
        if re.search(r"\bresmgr_attach\s*\(", cf.text):
            anchor = cf
            break
    anchor = anchor or proj.c_files[0]
    for step in steps:
        if not present[step]:
            out.append(_findings_for(
                "R1", "Medium", anchor.rel, 1,
                "Resource manager is missing a lifecycle step: %s()." % step,
                "A QNX resource manager must follow: dispatch_create() -> "
                "iofunc_func_init() -> iofunc_attr_init() -> resmgr_attach() -> "
                "dispatch_block() -> dispatch_handler(). Skipping a step leaves "
                "the manager half-initialised (uninitialised attributes, "
                "callbacks never installed, or a dispatch loop that never "
                "dispatches).",
                "Follow the documented order; see the QNX resource-manager "
                "tutorial (dispatch_create, iofunc_func_init, iofunc_attr_init, "
                "resmgr_attach, then the dispatch_block/dispatch_handler "
                "loop)."))
    # Order: setup must happen before resmgr_attach.
    for cf in proj.c_files:
        attach = [c.line for c in iter_calls(cf, "resmgr_attach")]
        if not attach:
            continue
        first_attach = min(attach)
        for step in ("dispatch_create", "iofunc_func_init", "iofunc_attr_init"):
            for c in iter_calls(cf, step):
                if c.line > first_attach:
                    out.append(_findings_for(
                        "R1", "Medium", cf.rel, c.line,
                        "%s() is called after resmgr_attach()." % step,
                        "Setup (dispatch context, callback tables, attributes) "
                        "must happen before the pathname is attached; attaching "
                        "first exposes a half-initialised manager to clients.",
                        "Move %s() before resmgr_attach()." % step))
                    break
        # dispatch_block must precede dispatch_handler in the loop.
        blocks = [c.line for c in iter_calls(cf, "dispatch_block")]
        handlers = [c.line for c in iter_calls(cf, "dispatch_handler")]
        if blocks and handlers and min(handlers) < min(blocks):
            out.append(_findings_for(
                "R1", "Medium", cf.rel, min(handlers),
                "dispatch_handler() appears before dispatch_block().",
                "The dispatch loop is: ctx = dispatch_block(ctx); "
                "dispatch_handler(ctx); — blocking first, then dispatching the "
                "received message.",
                "Reorder the loop to dispatch_block() then dispatch_handler()."))
    # Include order: <sys/dispatch.h> after <sys/iofunc.h>.
    for cf in proj.c_files:
        disp = io = None
        for ln, txt in enumerate(cf.lines, start=1):
            if re.search(r'#\s*include\s*<sys/dispatch\.h>', txt):
                disp = ln
            if re.search(r'#\s*include\s*<sys/iofunc\.h>', txt):
                io = ln
        if disp is not None and io is not None and disp < io:
            out.append(_findings_for(
                "R1", "Low", cf.rel, disp,
                "<sys/dispatch.h> is included before <sys/iofunc.h>.",
                "QNX docs: include <sys/dispatch.h> after <sys/iofunc.h> to "
                "avoid redefinition warnings; the dispatch header depends on "
                "the iofunc definitions.",
                "Move the #include <sys/dispatch.h> below #include "
                "<sys/iofunc.h>."))
    return out


def _io_handlers(proj: Project):
    """Return {function_name: (cfile, line)} for resmgr I/O callbacks."""
    handlers = {}
    for cf in proj.c_files:
        for ln, m in find_all(
                cf, r"\b(?:io_funcs|connect_funcs)\s*\.\s*\w+\s*=\s*([A-Za-z_]\w*)\s*;"):
            handlers[m.group(1)] = (cf, ln)
        for fn in cf.functions:
            # Signature region: from the function start to its opening brace.
            brace_line = fn.body_lines[0][0] if fn.body_lines else fn.start
            sig = "\n".join(cf.clean[fn.start - 1:brace_line])
            if re.search(r"resmgr_context_t\s*\*", sig) and re.search(
                    r"\bio_(read|write|msg|open|close|stat|devctl|unlink|notify)_t\s*\*",
                    sig):
                handlers.setdefault(fn.name, (cf, fn.start))
    return handlers


def check_r2(proj: Project):
    """Unbounded / blocking work in an I/O callback."""
    out = []
    handlers = _io_handlers(proj)
    for name, (cf, _) in handlers.items():
        fn = next((f for f in cf.functions if f.name == name), None)
        if fn is None:
            continue
        for ln, txt in fn.body_lines:
            if re.search(r"\b(sleep|usleep|nanosleep|delay)\s*\(", txt):
                out.append(_findings_for(
                    "R2", "Medium", cf.rel, ln,
                    "Blocking sleep in I/O callback '%s()'." % name,
                    "The dispatch loop is single-threaded and serialised by "
                    "MsgReceive: any long or blocking work in an io_read/io_write/"
                    "io_msg callback stops every other client of this resource "
                    "manager.",
                    "Do bounded validation and enqueue the work for another "
                    "thread; never sleep or block in a callback."))
            elif re.search(r"\bMsgSend\w*\s*\(|\bMsgReceive(?!Pulse)\w*\s*\(", txt):
                out.append(_findings_for(
                    "R2", "Medium", cf.rel, ln,
                    "Blocking IPC inside I/O callback '%s()'." % name,
                    "The dispatch loop is single-threaded and serialised by "
                    "MsgReceive: blocking on IPC inside a callback stops every "
                    "other client — and can deadlock if the other end waits for "
                    "this manager.",
                    "Do bounded validation and enqueue the work; never call "
                    "MsgSend/MsgReceive from a callback."))
            elif re.search(r"\bwhile\s*\(\s*1\s*\)|\bwhile\s*\(\s*true\s*\)|"
                           r"\bfor\s*\(\s*;\s*;\s*\)", txt):
                out.append(_findings_for(
                    "R2", "Medium", cf.rel, ln,
                    "Unbounded loop inside I/O callback '%s()'." % name,
                    "The dispatch loop is single-threaded and serialised by "
                    "MsgReceive: an unbounded loop in a callback stops every "
                    "other client of this resource manager.",
                    "Bound the loop (by the client's nbytes / the reply buffer "
                    "size) and return promptly."))
    return out


def check_r3(proj: Project):
    """Shutdown path without resmgr_detach()/dispatch_destroy()."""
    out = []
    if not (proj.has_api("resmgr_attach") or proj.has_api("dispatch_create")):
        return out
    text = proj.c_text()
    has_cleanup = ("resmgr_detach" in text) and ("dispatch_destroy" in text)
    if has_cleanup:
        return out
    has_signal = bool(re.search(r"\b(signal|sigaction)\s*\(", text))
    for cf in proj.c_files:
        for lp in extract_loops(cf):
            if not re.search(r"\b(dispatch_block|dispatch_handler)\s*\(",
                             lp.body):
                continue
            # An exit path exists if: a signal handler is registered, the
            # loop condition can end, or the (infinite) loop body can break.
            finite = lp.cond not in ("", "1", "true", ";;")
            can_break = bool(re.search(r"^\s*break\s*;",
                                        lp.body, re.M))
            if has_signal or finite or can_break:
                line = None
                for ln, txt in enumerate(cf.lines, start=1):
                    if re.search(r"\b(signal|sigaction)\s*\(", txt):
                        line = ln
                        break
                line = line or lp.start
                out.append(_findings_for(
                    "R3", "Medium", cf.rel, line,
                    "Resource manager has a shutdown path but never calls resmgr_detach()/dispatch_destroy().",
                    "Shutdown must: stop and wake the dispatch loop, wait for it "
                    "to return, detach the pathname with resmgr_detach() and "
                    "destroy the dispatch context with dispatch_destroy(). "
                    "Otherwise the pathname stays registered and the dispatch "
                    "context leaks. (A for(;;) daemon with no signal handler has "
                    "no shutdown path and is not flagged.)",
                    "In the shutdown path, call resmgr_detach() then "
                    "dispatch_destroy() after the dispatch loop returns."))
                return out
    return out


# ------------------------------------------------------------- B: build


def _classic_buildfiles(proj: Project):
    return [bf for bf in proj.build_files]


def check_b1(proj: Project):
    """QNX buildfile missing or incomplete."""
    out = []
    classic = [bf for bf in proj.build_files
               if bf[0].lower().endswith((".mk", "makefile"))
               or bf[0].lower() == "makefile"]
    has_cmake = bool(proj.cmake_files)
    if not classic and not has_cmake:
        out.append(_findings_for(
            "B1", "Medium", ".", 1,
            "No QNX buildfile found (no common.mk/Makefile/CMakeLists.txt).",
            "A QNX 8.0 project needs a build description: a Momentics "
            "common.mk + recurse.mk structure, or a CMakeLists.txt that "
            "references QNX. Without one the project cannot be built for a "
            "QNX target at all.",
            "Add a Momentics buildfile set (common.mk with the QCONFIG header, "
            "NAME, PINFO, qtargets.mk) or a CMakeLists.txt using the QNX "
            "toolchain (QNX_TARGET / qnx_add_usemsg())."))
        return out
    # --- classic Momentics checks
    common = None
    for rel, lines in classic:
        if rel.lower().endswith("common.mk"):
            common = (rel, lines)
            break
    if classic and common is None:
        out.append(_findings_for(
            "B1", "Medium", ".", 1,
            "Classic QNX project without a common.mk.",
            "In the Momentics structure every variant Makefile includes a "
            "shared common.mk (QCONFIG header, NAME, PINFO, qtargets.mk). "
            "Without it the variant Makefiles have no target definition.",
            "Add common.mk with the standard 4-line QCONFIG header."))
    if common is not None:
        rel, lines = common
        text = "\n".join(lines)
        if not re.search(r"QCONFIG\s*=\s*qconfig\.mk", text):
            out.append(_findings_for(
                "B1", "Medium", rel, 1,
                "common.mk does not define QCONFIG=qconfig.mk.",
                "The first four lines of common.mk (QCONFIG=qconfig.mk plus "
                "include $(QCONFIG)) must not be changed; they wire the file "
                "into the QNX build system.",
                "Start common.mk with:\nifndef QCONFIG\nQCONFIG=qconfig.mk\n"
                "endif\ninclude $(QCONFIG)"))
        elif not re.search(r"include\s*\$\(QCONFIG\)", text):
            out.append(_findings_for(
                "B1", "Medium", rel, 1,
                "common.mk does not include $(QCONFIG).",
                "The QCONFIG header must be included so the QNX build macros "
                "resolve (MKFILES_ROOT, qtargets.mk).",
                "Add 'include $(QCONFIG)' after the QCONFIG definition."))
        if not re.search(r"qtargets\.mk", text):
            out.append(_findings_for(
                "B1", "Medium", rel, 1,
                "common.mk does not include $(MKFILES_ROOT)/qtargets.mk.",
                "qtargets.mk is what turns NAME/LIBS/PINFO into an actual "
                "build target; without it nothing is built.",
                "Add 'include $(MKFILES_ROOT)/qtargets.mk' at the end of "
                "common.mk."))
        if not re.search(r"^NAME\s*=", text, re.M):
            out.append(_findings_for(
                "B1", "Low", rel, 1,
                "common.mk does not define NAME (the executable name).",
                "NAME is the output binary name; without it the build has no "
                "target to produce.",
                "Add 'NAME=<binary-name>' to common.mk."))
        if not re.search(r"PINFO", text):
            out.append(_findings_for(
                "B1", "Low", rel, 1,
                "common.mk has no PINFO block.",
                "PINFO DESCRIPTION documents the binary in the image and in "
                "'use' output; official QNX samples always carry one.",
                "Add a PINFO block, e.g.:\ndefine PINFO\nPINFO DESCRIPTION=...\n"
                "endef"))
    # Makefile structure: LIST= needs recurse.mk; leaf needs common.mk.
    # (Only files actually named Makefile are leaf Makefiles; common.mk and
    # recurse.mk themselves are not.)
    for rel, lines in classic:
        if rel.rsplit("/", 1)[-1].lower() != "makefile":
            continue
        text = "\n".join(lines)
        is_root = "/" not in rel
        if re.search(r"^\s*LIST\s*=", text, re.M):
            if "recurse.mk" not in text:
                out.append(_findings_for(
                    "B1", "Low", rel, 1,
                    "Makefile sets LIST= but does not include recurse.mk.",
                    "LIST=CPU / LIST=VARIANT Makefiles recurse into "
                    "subdirectories via recurse.mk; without the include the "
                    "recursion never happens.",
                    "Add 'include recurse.mk' to this Makefile."))
        elif not is_root and "common.mk" not in text \
                and "qtargets.mk" not in text:
            out.append(_findings_for(
                "B1", "Low", rel, 1,
                "Leaf Makefile includes neither common.mk nor qtargets.mk.",
                "A variant-level Makefile must include ../../common.mk (or "
                "equivalent) so the build definitions apply.",
                "Add 'include ../../common.mk' (adjust the relative path)."))
    # Target CPU mentioned anywhere?
    if classic:
        hay = "\n".join("\n".join(l) for _, l in classic)
        hay += "\n" + "\n".join(rel for rel, _ in classic)
        if not re.search(r"\b(aarch64|x86_64|armv7|arm64)\b", hay) and \
                not re.search(r"\bCPU\s*=", hay):
            out.append(_findings_for(
                "B1", "Low", ".", 1,
                "No QNX target CPU is named (aarch64/x86_64) in the buildfiles.",
                "A QNX build must say which CPU it targets — via the CPU "
                "directory (aarch64/x86_64), a CPU= assignment, or a qcc "
                "-Vgcc_nto<arch> invocation.",
                "Name the target CPU, e.g. an aarch64/ or x86_64/ variant "
                "directory."))
    # --- CMake checks (project level)
    if has_cmake:
        cmake_text = "\n".join("\n".join(l) for _, l in proj.cmake_files)
        markers = ("QNX_TARGET", "qnx_add_usemsg", "CMAKE_SYSTEM_PROCESSOR",
                   "CMAKE_SYSTEM_NAME", "qnx", "QNX")
        if not any(m in cmake_text for m in markers):
            rel = proj.cmake_files[0][0]
            out.append(_findings_for(
                "B1", "Medium", rel, 1,
                "CMakeLists.txt has no QNX reference (no QNX_TARGET, qnx_add_usemsg(), CMAKE_SYSTEM_PROCESSOR, ...).",
                "A CMake project targeting QNX 8.0 must wire in the QNX "
                "toolchain — otherwise it builds a host binary, not a QNX one.",
                "Use the QNX CMake toolchain (CMAKE_SYSTEM_NAME QNX, "
                "QNX_TARGET) and qnx_add_usemsg() for executables."))
    return out


def check_b2(proj: Project):
    """No open-source license detected."""
    if proj.license_files:
        return []
    for cf in proj.c_files:
        # License headers live in comments: check the ORIGINAL lines, not
        # the comment-stripped text.
        raw = "\n".join(cf.lines)
        if "Copyright" in raw and re.search(
                r"license|licensed|SPDX-License-Identifier", raw, re.I):
            return []
    return [_findings_for(
        "B2", "Low", ".", 1,
        "No open-source license detected (no LICENSE file, no license header).",
        "Devpost requires a detectable open-source license in the repository "
        "(shown in the repo About section). Without one the submission can be "
        "rejected at the eligibility check.",
        "Add a LICENSE file (e.g. Apache-2.0) and a copyright header to the "
        "sources.")]


def check_b3(proj: Project):
    """__QNXNTO__ is deprecated in SDP 8.0."""
    out = []
    for cf in proj.c_files:
        for ln, m in find_all(cf, r"\b__QNXNTO__\b"):
            out.append(_findings_for(
                "B3", "Medium", cf.rel, ln,
                "__QNXNTO__ is deprecated in QNX SDP 8.0.",
                "__QNXNTO__ is deprecated in SDP 8.0; the supported macro is "
                "__QNX__, whose value is the version x 100 (QNX 8.0 -> 800).",
                "Replace __QNXNTO__ with __QNX__ (e.g. '#if __QNX__ >= 800')."))
    return out


def check_b4(proj: Project):
    """Missing .use file for the executable."""
    out = []
    use_basenames = {u.rsplit("/", 1)[-1] for u in proj.use_files}
    # Classic Momentics: NAME from common.mk / Makefile.
    name = None
    name_loc = None
    for rel, lines in proj.build_files:
        for ln, txt in enumerate(lines, start=1):
            m = re.match(r"\s*NAME\s*=\s*(\S+)", txt)
            if m and name is None:
                name = m.group(1)
                name_loc = (rel, ln)
        for ln, txt in enumerate(lines, start=1):
            m = re.search(r"USEFILE\s*=\s*(\S+)", txt)
            if m:
                want = m.group(1)
                want = want.replace("$(NAME)", name or "")
                want = want.replace("$(PROJECT_ROOT)", "")
                want = want.strip("/").rsplit("/", 1)[-1]
                if want and want not in use_basenames:
                    out.append(_findings_for(
                        "B4", "Medium", rel, ln,
                        "USEFILE refers to '%s' but no such .use file exists." % want,
                        "For an executable the project needs a .use file (usage "
                        "information); without it the build fails to produce the "
                        "executable.",
                        "Add the missing .use file."))
                return out
    if name is not None and (name + ".use") not in use_basenames:
        rel, ln = name_loc
        out.append(_findings_for(
            "B4", "Medium", rel, ln,
            "No <%s.use> file for the executable '%s'." % (name, name),
            "For an executable the project needs a .use file (usage "
            "information); without it the build fails to produce the "
            "executable.",
            "Add %s.use next to the buildfiles." % name))
    # CMake: qnx_add_usemsg() needs a .use file too.
    if proj.cmake_files and not proj.use_files:
        for rel, lines in proj.cmake_files:
            if any("qnx_add_usemsg" in l for l in lines):
                out.append(_findings_for(
                    "B4", "Medium", rel, 1,
                    "qnx_add_usemsg() is used but no .use file exists.",
                    "qnx_add_usemsg() embeds the usage message from the "
                    "project's .use file; without it the build fails.",
                    "Add a <name>.use file to the project."))
                break
    return out


# --------------------------------------------------------- T: real-time


def check_t1(proj: Project):
    """Real-time hazards: clock, scheduling, blocking in the server loop."""
    out = []
    for cf in proj.c_files:
        for call in iter_calls(cf, "timer_create"):
            args = split_args(call.args)
            if args and "CLOCK_REALTIME" in args[0]:
                out.append(_findings_for(
                    "T1", "Medium", cf.rel, call.line,
                    "timer_create() uses CLOCK_REALTIME.",
                    "CLOCK_REALTIME can jump (NTP, manual setting), which "
                    "breaks determinism. CLOCK_MONOTONIC always moves forward "
                    "and cannot be changed — it is the correct clock for "
                    "timeouts and durations.",
                    "Use CLOCK_MONOTONIC in timer_create()."))
        for ln, m in find_all(
                cf, r"\b(?:SchedSet|sched_setscheduler|pthread_setschedparam)\s*\("):
            # find the call's args to check the policy
            for call in iter_calls(cf, m.group(0).split("(")[0].strip()):
                if call.line == ln and "SCHED_OTHER" in call.args:
                    out.append(_findings_for(
                        "T1", "Medium", cf.rel, ln,
                        "Server thread scheduled with SCHED_OTHER.",
                        "A thread that serves QNX messages should run at "
                        "SCHED_FIFO or SCHED_RR so its priority is honoured by "
                        "the microkernel; SCHED_OTHER is a timesharing policy "
                        "and breaks real-time guarantees.",
                        "Use SCHED_FIFO or SCHED_RR for server threads."))
                    break
        for ln, m in find_all(cf, r"sched_priority\s*=\s*(\d+)"):
            if int(m.group(1)) > 255:
                out.append(_findings_for(
                    "T1", "Medium", cf.rel, ln,
                    "Scheduling priority %s is out of range (QNX priorities are 1..255)."
                    % m.group(1),
                    "QNX thread priorities run from 1 to 255. A value above 255 "
                    "is rejected by the kernel (or silently clamped), so the "
                    "thread does not run at the intended priority.",
                    "Use a priority in 1..255 (server threads typically 10..63; "
                    "safety supervisors higher)."))
        for lp in extract_loops(cf):
            if not re.search(r"\b(MsgReceive(?!Pulse)\w*|dispatch_block)\s*\(",
                             lp.body):
                continue
            for ln, txt in _loop_body_lines(cf, lp):
                if re.search(r"\b(sleep|usleep|nanosleep|delay)\s*\(", txt):
                    out.append(_findings_for(
                        "T1", "Low", cf.rel, ln,
                        "Sleep/delay inside the single server loop.",
                        "The dispatch/MsgReceive loop is single-threaded: "
                        "sleeping in it blocks every client of this server. "
                        "Use a pulse or a timer (timer_create with "
                        "CLOCK_MONOTONIC) to wake the loop instead.",
                        "Replace the sleep with a timer pulse delivered to the "
                        "server channel."))
                    break
    return out


def check_t2(proj: Project):
    """MsgSend() without a preceding TimerTimeout()."""
    out = []
    for cf in proj.c_files:
        for fn in cf.functions:
            named = {}   # var -> line where it got a name_open / cross-process ConnectAttach
            for call in iter_calls(cf, "name_open"):
                m = re.search(r"([A-Za-z_]\w*)\s*=\s*name_open\s*\(", fn.body)
                if m:
                    named[m.group(1)] = call.line
            for call in iter_calls(cf, "ConnectAttach"):
                args = split_args(call.args)
                if len(args) >= 2:
                    pid = args[1].strip()
                    if pid not in ("0", "0x0", "NULL"):
                        m = re.search(r"([A-Za-z_]\w*)\s*=\s*ConnectAttach\s*\(",
                                      fn.body)
                        if m:
                            named[m.group(1)] = call.line
            if not named:
                continue
            for call in list(iter_calls(cf, "MsgSend")) + \
                    list(iter_calls(cf, "MsgSendv")):
                if call.line < fn.start or call.line > fn.end:
                    continue
                args = split_args(call.args)
                if not args:
                    continue
                target = args[0].strip()
                if target not in named:
                    continue  # fd-based (open()) or untraceable: out of scope
                # TimerTimeout with CLOCK_MONOTONIC before this MsgSend?
                ok = False
                wrong_clock = False
                for tc in list(iter_calls(cf, "TimerTimeout")) + \
                        list(iter_calls(cf, "timer_timeout")):
                    if fn.start <= tc.line < call.line:
                        if "CLOCK_MONOTONIC" in tc.args:
                            ok = True
                        elif "CLOCK_REALTIME" in tc.args:
                            wrong_clock = True
                if ok:
                    continue
                if wrong_clock:
                    out.append(_findings_for(
                        "T2", "Medium", cf.rel, call.line,
                        "MsgSend() on '%s' is guarded by TimerTimeout() with CLOCK_REALTIME."
                        % target,
                        "CLOCK_REALTIME can jump, so a timeout measured on it is "
                        "not reliable. Without a correct timeout the client can "
                        "block forever if the server is alive but never replies.",
                        "Call TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | "
                        "_NTO_TIMEOUT_REPLY, ...) immediately before MsgSend()."))
                else:
                    out.append(_findings_for(
                        "T2", "Medium", cf.rel, call.line,
                        "MsgSend() on '%s' has no preceding TimerTimeout()."
                        % target,
                        "Without a timeout the client can wait forever if the "
                        "server is alive but never replies (the server-side bug "
                        "M1). TimerTimeout() must be called immediately before "
                        "the call it is meant to time out.",
                        "Call TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_SEND | "
                        "_NTO_TIMEOUT_REPLY, ...) immediately before MsgSend()."))
    return out


CHECKS = [
    check_m1, check_m2, check_m3, check_m4, check_m5, check_m6, check_m7,
    check_m8, check_m9, check_r1, check_r2, check_r3, check_b1, check_b2,
    check_b3, check_b4, check_t1, check_t2,
]


# Check function -> rule id, so a rules file can disable built-ins.
CHECK_RULES = ["M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9",
               "R1", "R2", "R3", "B1", "B2", "B3", "B4", "T1", "T2"]


def run_all_checks(proj: Project, disable=frozenset()):
    findings = []
    for rule, check in zip(CHECK_RULES, CHECKS):
        if rule in disable:
            continue
        findings.extend(check(proj))
    # deterministic order: severity, rule, file, line
    sev_rank = {"High": 0, "Medium": 1, "Low": 2}
    findings.sort(key=lambda f: (sev_rank.get(f.severity, 3), f.rule,
                                 f.file, f.line))
    return findings
