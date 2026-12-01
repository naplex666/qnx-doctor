"""QNX Doctor — static analyzer for QNX 8.0 projects (host tool, Linux).

Findings model: every finding carries the rule id, severity, location,
a short message, a QNX-specific explanation, and a fix suggestion.
"""

from __future__ import annotations

from dataclasses import dataclass, field

VERSION = "1.0.0"

SEVERITIES = ("High", "Medium", "Low")


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    file: str
    line: int
    message: str
    explanation: str
    suggestion: str

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "file": self.file,
            "line": self.line,
            "message": self.message,
            "explanation": self.explanation,
            "suggestion": self.suggestion,
        }


@dataclass
class RuleInfo:
    rule: str
    title: str
    severity: str
    category: str
    description: str


# Canonical rule catalogue. Severity is the default severity; a few rules
# downgrade per call site (documented in rules.py).
RULES = [
    RuleInfo("M1", "Server must reply to every message", "High", "Message passing",
             "In QNX Neutrino every MsgSend() blocks the client until the server "
             "replies (MsgReply/MsgError). A receive path that never replies leaves "
             "the client REPLY-blocked forever."),
    RuleInfo("M2", "ChannelCreate() must be called only once", "High", "Message passing",
             "A channel belongs to the process, not to the thread that created it. "
             "Creating a channel per thread or per loop iteration leaks channels "
             "and fragments the server endpoint."),
    RuleInfo("M3", "Multi-threaded server without _NTO_CHF_UNBLOCK", "High", "Message passing",
             "QNX docs: 'it isn't possible to write a reliable server with this "
             "flag off, except in very special situations'. Without the flag the "
             "server never learns that a REPLY-blocked client unblocked (signal / "
             "timeout), so it keeps working on a dead request and can hold "
             "resources forever."),
    RuleInfo("M4", "Priority inheritance disabled (_NTO_CHF_FIXED_PRIORITY)", "High", "Message passing",
             "By default a QNX receiver inherits the sender's priority, which "
             "prevents priority inversion. _NTO_CHF_FIXED_PRIORITY turns that off. "
             "Measured on QNX 8.0 (ChronoQNX, QNX Global Hackathon 2026): 378-659 "
             "priority inversions with this flag vs 0 with normal inheritance."),
    RuleInfo("M5", "Connection/channel leak (no matching detach/destroy)", "Medium", "Message passing",
             "ConnectAttach() inside a loop without ConnectDetach() leaks a "
             "connection on every iteration. Channel and connection IDs share one "
             "ID space; a long-running server eventually runs out of IDs."),
    RuleInfo("M6", "Disconnect pulse not handled (scoid leak)", "High", "Message passing",
             "When a channel is created with _NTO_CHF_DISCONNECT (or via "
             "name_attach(), which sets DISCONNECT + COID_DISCONNECT + UNBLOCK "
             "automatically), the server receives a _PULSE_CODE_DISCONNECT pulse "
             "when a client disconnects and MUST call ConnectDetach(pulse.scoid). "
             "Failure leaves an invalid server connection ID that can't be "
             "reused; over time the server runs out of IDs (real bug: chid keeps "
             "rising until fatal)."),
    RuleInfo("M7", "name_open() result not checked", "Medium", "Message passing",
             "name_open() fails (-1) when the server is not registered (yet). A "
             "client that MsgSend()s on an unchecked coid blocks or fails "
             "mysteriously instead of reporting 'server not found'."),
    RuleInfo("M8", "MsgReply() with a negative status", "Medium", "Message passing",
             "MsgSend_r() interprets a negative reply status as an errno, so the "
             "client thinks the call failed even though the server replied "
             "successfully. Use MsgError(rcvid, err) to report an error, never a "
             "negative status in MsgReply()."),
    RuleInfo("M9", "Long work after MsgReply() at inherited priority", "Medium", "Message passing",
             "After MsgReply() the server thread keeps the inherited priority "
             "until it is changed explicitly or another client's message arrives. "
             "Doing long work after the reply at a high inherited priority can "
             "starve other threads. Reply last, then loop back to MsgReceive()."),
    RuleInfo("R1", "Resource-manager lifecycle incomplete or out of order", "Medium", "Resource manager",
             "A QNX resource manager must follow: dispatch_create() -> "
             "iofunc_func_init() -> iofunc_attr_init() -> resmgr_attach() -> "
             "dispatch_block() -> dispatch_handler(). <sys/dispatch.h> must be "
             "included after <sys/iofunc.h>."),
    RuleInfo("R2", "Unbounded / blocking work in an I/O callback", "Medium", "Resource manager",
             "The dispatch loop is single-threaded and serialised by MsgReceive: "
             "any long or blocking work in an io_read/io_write/io_msg callback "
             "stops every other client. Callbacks must do bounded validation and "
             "enqueue work, never sleep or block on IPC."),
    RuleInfo("R3", "Shutdown path without resmgr_detach()/dispatch_destroy()", "Medium", "Resource manager",
             "When a resource manager has an explicit shutdown path (signal "
             "handler, exit condition on the dispatch loop, code after the loop) "
             "it must stop and wake the loop, wait for it to return, detach the "
             "pathname with resmgr_detach() and destroy the dispatch context with "
             "dispatch_destroy()."),
    RuleInfo("B1", "QNX buildfile missing or incomplete", "Medium", "Build",
             "A QNX 8.0 project needs a real build description: a Momentics "
             "common.mk (QCONFIG header, NAME, PINFO, qtargets.mk) with the "
             "recurse.mk structure, or a CMakeLists.txt that references QNX "
             "(QNX_TARGET, qnx_add_usemsg(), CMAKE_SYSTEM_PROCESSOR)."),
    RuleInfo("B2", "No open-source license detected", "Low", "Build",
             "Devpost requires a detectable open-source license in the repository "
             "(LICENSE file or a license header in the sources)."),
    RuleInfo("B3", "__QNXNTO__ is deprecated in SDP 8.0", "Medium", "Build",
             "__QNXNTO__ is deprecated in QNX SDP 8.0. Use __QNX__ instead; its "
             "value is the version x 100 (QNX 8.0 -> 800)."),
    RuleInfo("B4", "Missing .use file for the executable", "Medium", "Build",
             "A Momentics executable project needs a <name>.use file (usage "
             "information); without it the build fails to produce the "
             "executable. CMake projects using qnx_add_usemsg() need one too."),
    RuleInfo("T1", "Real-time hazard: clock, scheduling or blocking in the server loop", "Medium", "Real-time",
             "Real-time code must use CLOCK_MONOTONIC (CLOCK_REALTIME can jump), "
             "run server threads at SCHED_FIFO/SCHED_RR with a priority in "
             "1..255, and never sleep/block inside the single server loop."),
    RuleInfo("T2", "MsgSend() without a preceding TimerTimeout()", "Medium", "Real-time",
             "Without TimerTimeout() a MsgSend() to a named or cross-process "
             "server can block forever if the server is alive but never replies. "
             "Set a timeout with CLOCK_MONOTONIC (_NTO_TIMEOUT_SEND | "
             "_NTO_TIMEOUT_REPLY) immediately before the send."),
]

RULE_INFO = {r.rule: r for r in RULES}
