# Clean fixture — QNX Doctor

A correct QNX 8.0 project (message-passing server + resource manager).
QNX Doctor must report **0 findings** on this directory.

- Target: QNX Neutrino 8.0 (`__QNX__` = 800), aarch64
- Toolchain: `qcc -Vgcc_ntoaarch64le` (QNX SDP 8.0, GCC 12.2.0)
- Build: Momentics Makefiles (`common.mk`, recurse into `aarch64/le`)
