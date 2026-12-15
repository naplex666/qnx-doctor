# Validation — QNX Doctor v1.0.0

Validated 1 Dec 2026 (23:xx WIB) on the build VM (Python 3.12.3, Linux).
Tool version: 1.0.0. No network calls inside the tool; stdlib only.

## Fixture results (end-to-end)

| Target | Findings | Exit code | Verdict |
|--------|----------|-----------|---------|
| `tests/fixtures/clean` | **0** | 0 | PASS — correct QNX code is clean |
| `tests/fixtures/vulnerable` | **29** (High 7, Medium 18, Low 4) | 1 | PASS — every planted bug found |

### Vulnerable fixture — per-rule counts (expected = actual)

M1×2, M2×2, M3×1, M4×1, M5×1, M6×2, M7×1, M8×1, M9×1, R1×3, R2×3, R3×1,
B1×2, B2×1, B3×1, B4×1, T1×3, T2×2 = **29 findings, all 18 rules hit**.
Full list with line numbers: `tests/fixtures/EXPECTED.md`.

## Real QNX samples — zero false positives

Cloned 1 Dec 2026 from gitlab.com/qnx (`--depth 1`):

| Sample | Description | Findings | Exit code |
|--------|-------------|----------|-----------|
| `rpi-mailbox` | Raspberry Pi mailbox resource manager (Momentics Makefiles) | **0** | 0 |
| `rpi-gpio` | GPIO resource manager + client + Python bindings (CMake) | **0** | 0 |

Both samples exercise the patterns the checks are tuned against:
`ChannelCreate(_NTO_CHF_PRIVATE)` pulse channels, `ConnectAttach` with
`_NTO_SIDE_CHANNEL`, `MsgSend` on `open()` file descriptors, resmgr
`dispatch_create → resmgr_attach → dispatch_block/dispatch_handler` with a
`for(;;)` daemon loop and no `resmgr_detach()`, `SCHED_FIFO` via `SchedSet`,
`$QNXLicenseC` headers, classic `common.mk` + CMake `QNX_TARGET` builds.

Two calibration fixes were needed to reach 0 FP (both are now in the tool):

1. **B2** checked the comment-stripped text, but license headers live in
   comments — it now checks the original lines (case-insensitive).
2. **B1** flagged `common.mk` itself as a "leaf Makefile" — the leaf check
   now only applies to files actually named `Makefile`.

## Output formats

- **Text:** `python3 -m qnx_doctor <dir>` — grouped findings with QNX
  explanation + fix; verified on both fixtures.
- **JSON (`--json`):** parses cleanly (`json.load`), 29 findings on the
  vulnerable fixture, summary counts match.
- **HTML (`--html`):** single self-contained file (19.926 bytes on the
  vulnerable fixture), **0 external references** (no `<link>`, no
  `<script>`, no `http(s)://`), contains all findings including the
  ChronoQNX M4 citation (378–659 inversions) and the
  `_PULSE_CODE_DISCONNECT` / `ConnectDetach(pulse.scoid)` guidance.

## Test suite

`python3 -m unittest discover -s tests -v` — **7 tests, all pass**:

- clean fixture → 0 findings, exit 0
- vulnerable fixture → exact per-rule counts (29 total), exit 1
- text output contains all 18 rule ids
- HTML report is self-contained and contains expected content
- missing directory → exit 2; no args → exit 2
- official samples (`/tmp/qnx-samples/rpi-mailbox`, `rpi-gpio`) → 0 findings

## Deliberate scoping (documented in the code + README)

- **M3** skips `_NTO_CHF_PRIVATE` channels (intra-process pulse channels).
- **T2** applies to direct IPC (`name_open` / cross-process `ConnectAttach`);
  `MsgSend()` on an `open()` fd is idiomatic QNX and is not flagged.
- **R3** only fires when an explicit shutdown path exists; a `for(;;)`
  daemon is correct QNX practice.
- **B1** does not require a QNX version string in buildfiles (official
  samples do not pin one there).
- **M1** treats `rcvid == -1` (failed receive) and `rcvid == 0` (pulse) as
  legitimate early exits — pulses are never replied to.

## Known limitations (v1)

- Heuristic C parser (regex + brace matching), not a full C parser:
  unusual formatting (e.g. `MsgReceive` inside a macro, deeply nested
  conditions) can be missed. The tool stays conservative: a check that
  cannot prove a defect does not fire.
- M1's reply-guarantee analysis is intra-procedural (a reply delegated to
  another function via `rcvid` is recognised; deeper delegation is not).
- No `qcc` cross-compile check: validating a real QNX build needs the SDP
  (free via QNX Everywhere, not downloaded in this VM). Static checks +
  buildfile checks are the v1 evidence.

## v1.1.0 addendum (14 Dec 2026) — custom rules

Changes: YAML custom-rules engine (`--rules FILE`, auto-loaded
`qnx-doctor.yaml` in the project root, built-in subset parser — still
stdlib-only, no network), `disable: [...]` for built-ins, per-finding
suppression (`qnx-doctor: ignore RULE`), and `--list-rules`. No built-in
check changed; the default run is byte-identical apart from the version
string.

Re-verified 14 Dec 2026:

| Target | Findings | Exit code | Verdict |
|--------|----------|-----------|---------|
| `tests/fixtures/clean` (default) | **0** | 0 | PASS — unchanged |
| `tests/fixtures/vulnerable` (default) | **29** (High 7, Medium 18, Low 4), all 18 rules | 1 | PASS — unchanged |
| clean + `examples/qnx-doctor.yaml` | **0** | 0 | PASS — example rules add no false positives |
| vulnerable + `examples/qnx-doctor.yaml` | **30** (29 + X2) | 1 | PASS — custom rule fires exactly once |
| missing / malformed rules file | error message | 2 | PASS — no traceback, no silent guess |

Test suite at that point: **12 tests**, 11 pass + 1 skipped (official
samples not checked out in that morning run). Superseded by the final
re-verification below.
New tests cover: custom rule firing (and not firing inside a comment),
`absent:` pairing, `disable:`, suppression comments, malformed rules
(exit 2), and `--list-rules`. JSON and HTML outputs re-verified on the
vulnerable fixture (HTML 20,000 bytes, 0 external references).

## Final re-verification (15 Dec 2026, before submit #3)

Re-run end-to-end on 15 Dec 2026 (Python 3.12, Linux), official samples
freshly cloned `--depth 1` from gitlab.com/qnx/projects:

| Target | Findings | Exit code | Verdict |
|--------|----------|-----------|---------|
| `tests/fixtures/clean` | **0** | 0 | PASS |
| `tests/fixtures/vulnerable` | **29** (High 7, Medium 18, Low 4), all 18 rules | 1 | PASS |
| clean + `examples/qnx-doctor.yaml` | **0** | 0 | PASS |
| vulnerable + `examples/qnx-doctor.yaml` | **30** (29 + X2) | 1 | PASS |
| `rpi-mailbox` (official sample) | **0** | 0 | PASS — zero false positives |
| `rpi-gpio` (official sample) | **0** | 0 | PASS — zero false positives |

JSON (`--json`) parses cleanly with matching summary counts; HTML
(`--html`) is a single self-contained file (20,000 bytes on the
vulnerable fixture, 0 external references). Test suite:
`python3 -m unittest discover -s tests -v` — **12/12 tests pass, no
skips** (the official-sample test ran against the fresh clones).
