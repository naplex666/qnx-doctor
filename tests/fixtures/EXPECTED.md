# Expected findings — vulnerable fixture

`python3 -m qnx_doctor tests/fixtures/vulnerable` must report exactly these
29 findings (7 High, 18 Medium, 4 Low) and exit 1. Line numbers refer to the
files in `tests/fixtures/vulnerable/`.

## server.c (19 findings)

| Line | Rule | Severity | Bug |
|------|------|----------|-----|
| 19 | B3 | Medium | `#ifdef __QNXNTO__` — deprecated in SDP 8.0, use `__QNX__` |
| 42 | M3 | High | `ChannelCreate(0)` in a multi-threaded server, no `_NTO_CHF_UNBLOCK` |
| 54 | M4 | High | `ChannelCreate(_NTO_CHF_FIXED_PRIORITY)` — priority inheritance off |
| 59 | M2 | High | `ChannelCreate()` inside a `for` loop (new channel per iteration) |
| 66 | M5 | Medium | `ConnectAttach()` inside a loop, no `ConnectDetach()` |
| 69 | T2 | Medium | `MsgSend()` on a cross-process connection, no `TimerTimeout()` |
| 73 | M6 | High | `_NTO_CHF_DISCONNECT` requested, `_PULSE_CODE_DISCONNECT` never handled |
| 73 | M6 | Medium | `_NTO_CHF_COID_DISCONNECT` requested, `_PULSE_CODE_COIDDEATH` never handled |
| 80 | T1 | Medium | `timer_create(CLOCK_REALTIME, ...)` — must be `CLOCK_MONOTONIC` |
| 84 | T1 | Medium | `sched_priority = 300` — QNX range is 1..255 |
| 88 | M7 | Medium | `name_open()` return value never checked for -1 |
| 91 | T2 | Medium | `MsgSend()` on a `name_open()` connection, no `TimerTimeout()` |
| 101 | M1 | High | `continue` skips the `MsgReply()` for a real message |
| 105 | M8 | Medium | `MsgReply(rcvid, -errno, ...)` — negative status read as errno |
| 111 | M9 | Medium | `flush_audit_log()` after `MsgReply()`, before next `MsgReceive()` |
| 113 | T1 | Low | `sleep(1)` inside the single server loop |
| 123 | M2 | High | `ChannelCreate()` inside `server_thread()`, spawned 4x in a loop |
| 138 | M1 | High | `broken_server()` receives messages but never replies |

## resmgr.c (7 findings)

| Line | Rule | Severity | Bug |
|------|------|----------|-----|
| 1 | R1 | Medium | Missing lifecycle step: `iofunc_attr_init()` |
| 1 | R1 | Medium | Missing lifecycle step: `dispatch_handler()` |
| 15 | R1 | Low | `<sys/dispatch.h>` included before `<sys/iofunc.h>` |
| 56 | R2 | Medium | `sleep(2)` inside I/O callback `write_bad()` |
| 58 | R2 | Medium | `MsgSend()` inside I/O callback `write_bad()` |
| 59 | R2 | Medium | `while (1)` inside I/O callback `write_bad()` |
| 70 | R3 | Medium | Shutdown path (`signal()` + `while (running)`) but no `resmgr_detach()` / `dispatch_destroy()` |

## Build (3 findings)

| Location | Rule | Severity | Bug |
|----------|------|----------|-----|
| common.mk:1 | B1 | Medium | `common.mk` never includes `$(MKFILES_ROOT)/qtargets.mk` |
| common.mk:1 | B1 | Low | `common.mk` has no `PINFO` block |
| common.mk:7 | B4 | Medium | No `myapp.use` file for executable `myapp` |
| project root | B2 | Low | No LICENSE file and no license header in any source file |

## Totals by rule

M1×2, M2×2, M3×1, M4×1, M5×1, M6×2, M7×1, M8×1, M9×1, R1×3, R2×3, R3×1,
B1×2, B2×1, B3×1, B4×1, T1×3, T2×2 = **29 findings, all 18 rules hit**.

## Clean fixture

`python3 -m qnx_doctor tests/fixtures/clean` must report **0 findings** and
exit 0.
