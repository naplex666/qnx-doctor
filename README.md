# QNX Doctor

**Static analyzer + build-health checker for QNX Neutrino 8.0 projects.**
A host-side developer tool (Linux) that finds QNX-specific bugs in C/C++
source *before* the code ever runs on a target.

Built for the [QNX Global Hackathon 2026](https://qnx.devpost.com/)
(Devpost, BlackBerry QNX) — category **Developer Tooling & Host Tools**.

## Why this exists

QNX Neutrino's microkernel + message-passing model creates failure modes
that do not exist on Linux: a server that forgets one `MsgReply()` leaves a
client REPLY-blocked forever; a missing `ConnectDetach(pulse.scoid)` leaks a
server connection ID on every client disconnect until the server runs out of
IDs; `_NTO_CHF_FIXED_PRIORITY` silently re-introduces priority inversion.
QNX developers have had no accessible static tooling for these traps.
QNX Doctor checks the source for them — and explains each finding in QNX
terms, with the fix.

## How it differs from ChronoQNX

[ChronoQNX](https://devpost.com/software/chronoqnx-deterministic-ipc-scheduling-jitter-profiler)
(submitted to the same hackathon) is a **dynamic** runtime profiler: it
measures IPC latency and scheduling jitter live on a QNX target in QEMU and
detects priority inversion as it happens. QNX Doctor is the complementary
**static** side: it reads the source and finds the bug *before* runtime —
no target, no QEMU, no SDP needed. Coverage is also wider: resource-manager
lifecycle, buildfiles, reply-guarantee, disconnect handling, and real-time
clock/timeout misuse, not only IPC timing. ChronoQNX's own measurements
validate our M4 check: with `_NTO_CHF_FIXED_PRIORITY` they measured **378–659
priority inversions** vs **0** with normal priority inheritance.

## Features

- **18 checks** across 4 areas (see table below), each verified against the
  official QNX 8.0 documentation and calibrated for **zero false positives**
  on the official QNX samples (`rpi-mailbox`, `rpi-gpio` from gitlab.com/qnx).
- **Plain-text, JSON (`--json`) and self-contained HTML (`--html`) reports.**
  The HTML report has no external resources — it works offline.
- **Your own rules (`--rules`, v1.1.0):** a `qnx-doctor.yaml` in the project
  root (auto-loaded) adds project-specific checks and can disable built-ins
  per project; one finding can be suppressed with a
  `qnx-doctor: ignore RULE` comment. `--list-rules` prints the catalogue.
  Still standard-library only — the YAML subset parser is built in.
- **Exit code 0** when clean, **1** when findings exist, **2** on usage error.
- **Python 3 standard library only.** No pip installs, no network calls.

## Install

Requires Python 3.8+ on a Linux host. No dependencies.

```sh
git clone https://github.com/naplex666/qnx-doctor.git
cd qnx-doctor
python3 -m qnx_doctor --version
```

## Usage

```sh
# Scan a QNX project directory
python3 -m qnx_doctor /path/to/project

# JSON output (for CI)
python3 -m qnx_doctor /path/to/project --json

# Human-readable HTML report
python3 -m qnx_doctor /path/to/project --html report.html

# List the 18 built-in checks
python3 -m qnx_doctor --list-rules
```

## Custom rules (v1.1.0)

Drop a `qnx-doctor.yaml` in the project root — it is loaded automatically
(or pass `--rules FILE`). It can disable built-ins for this project and add
your own checks, matched against the comment-stripped source (so a pattern
never fires inside a comment):

```yaml
disable: [M9]
rules:
  - id: X1
    severity: High
    pattern: '\bgets\s*\('
    message: 'gets() is banned: unbounded input into a fixed buffer.'
    suggestion: 'Use fgets(buf, sizeof(buf), stdin) instead.'
  - id: X2
    pattern: '\bConnectAttach\s*\('
    absent: '\bConnectDetach\s*\('   # only fire when the pair is missing
    files: '*.c'
    message: 'ConnectAttach() without any ConnectDetach() in this file.'
```

See [`examples/qnx-doctor.yaml`](examples/qnx-doctor.yaml). A malformed
rules file is a clear error (exit 2), never a silent guess. To suppress a
single finding, put `// qnx-doctor: ignore M9` on its line or the line
above (omit the rule id to suppress every rule on that line).

Example output:

```
server.c:101 [M1/High] This 'continue' skips the MsgReply() for the received message.
    Why (QNX): QNX Neutrino: every message must eventually be replied to...
    Fix: Reply (MsgReply/MsgError) on every path before 'continue' or 'return'...
```

## Integrate into your build

Exit code 1 on findings fails the build, so one target gates it. The tool
only needs to be on `PYTHONPATH` (clone it once, point at it):

Momentics `Makefile` (add to the top-level `Makefile` of your QNX project):

```make
QNX_DOCTOR ?= /path/to/qnx-doctor

check:
	PYTHONPATH=$(QNX_DOCTOR) python3 -m qnx_doctor .

.PHONY: check
```

CMake (`CMakeLists.txt`):

```cmake
add_custom_target(check
    COMMAND ${CMAKE_COMMAND} -E env PYTHONPATH=/path/to/qnx-doctor
            python3 -m qnx_doctor ${CMAKE_SOURCE_DIR}
    COMMENT "QNX Doctor: static checks for QNX 8.0 traps"
)
```

Run `make check` (or make `check` a dependency of your `all` target) and the
build stops on any finding — the bug is caught on the host, before the code
ever reaches a target.

## Checks

| Rule | Severity | What it finds |
|------|----------|---------------|
| M1 | High | Server path that never replies (`MsgReply`/`MsgError` missing) |
| M2 | High | `ChannelCreate()` called more than once (per thread / per loop) |
| M3 | High | Multi-threaded server without `_NTO_CHF_UNBLOCK` |
| M4 | High | `_NTO_CHF_FIXED_PRIORITY` — priority inheritance off (priority inversion) |
| M5 | Medium | `ConnectAttach()` in a loop without `ConnectDetach()` (connection leak) |
| M6 | High/Med/Low | Disconnect pulse not handled — `ConnectDetach(pulse.scoid)` missing |
| M7 | Medium | `name_open()` result never checked for -1 |
| M8 | Medium | `MsgReply()` with a negative status (read as errno by `MsgSend_r`) |
| M9 | Medium | Long work after `MsgReply()` at inherited priority |
| R1 | Medium/Low | Resource-manager lifecycle incomplete, out of order, or wrong include order |
| R2 | Medium | Unbounded / blocking work in an I/O callback |
| R3 | Medium | Shutdown path without `resmgr_detach()` / `dispatch_destroy()` |
| B1 | Medium/Low | QNX buildfile missing or incomplete (Momentics or CMake) |
| B2 | Low | No open-source license detected |
| B3 | Medium | `__QNXNTO__` — deprecated in SDP 8.0, use `__QNX__` (800 = v8.0) |
| B4 | Medium | Missing `.use` file for the executable |
| T1 | Medium/Low | Real-time hazards: `CLOCK_REALTIME`, `SCHED_OTHER`, priority > 255, sleep in server loop |
| T2 | Medium | `MsgSend()` without a preceding `TimerTimeout()` (`CLOCK_MONOTONIC`) |

Deliberate scoping decisions (to avoid false positives on official QNX code):

- **M3** only applies to multi-threaded *server* channels; channels created
  with `_NTO_CHF_PRIVATE` (the per-thread pulse pattern used by official
  samples) are out of scope.
- **M5/R3**: QNX daemons legitimately never call `ChannelDestroy` /
  `resmgr_detach` — those are only flagged for leak-prone patterns
  (attach in a loop) and explicit shutdown paths.
- **T2** applies to direct IPC (`name_open` / cross-process `ConnectAttach`);
  `MsgSend()` on a file descriptor from `open()` of a resource-manager path
  is idiomatic QNX and is not flagged.
- **B1** does not require a QNX version string in buildfiles; official
  samples do not pin one there (the version is conveyed by the `__QNX__`
  macro and the SDP).

## QNX 8.0, target, toolchain

- **QNX version:** QNX Neutrino RTOS 8.0 (SDP 8.0, free for non-commercial
  use via [QNX Everywhere](https://qnx.software)).
- **Host:** Linux (this tool runs on the host; it never needs to boot QNX).
- **Target:** `aarch64le` and `x86_64` (checked via buildfiles / CPU dirs).
- **Toolchain:** `qcc -Vgcc_ntoaarch64le` / `qcc -Vgcc_ntox86_64`
  (QNX SDP 8.0, GCC 12.2.0).
- **Build the tool itself:** nothing to build — pure Python 3 stdlib.
  Run the tests with `python3 -m unittest discover -s tests -v`.

## Validation

See [VALIDATION.md](VALIDATION.md) for the numbers:

- Clean fixture: **0 findings**, exit 0.
- Vulnerable fixture: **29 findings, all 18 rules hit**, exit 1
  (details in `tests/fixtures/EXPECTED.md`).
- Official QNX samples `rpi-mailbox` and `rpi-gpio` (gitlab.com/qnx,
  cloned 1 Dec 2026): **0 findings each**.
- v1.1.0 custom rules: the example rules file adds **0 findings** on the
  clean fixture and exactly one (X2) on the vulnerable fixture; the
  default run is unchanged (0 / 29 findings). Test suite: **12/12 tests
  pass, no skips** (final re-verification 15 Dec 2026, with the official
  `rpi-mailbox` + `rpi-gpio` samples checked out from
  gitlab.com/qnx/projects — 0 findings each).

## License

Apache License 2.0 — see [LICENSE](LICENSE).
