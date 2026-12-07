# Linux -> QNX 8.0 porting notes (for agents)

- Compiler: `qcc -Vgcc_ntox86_64` (QEMU x86_64) or `-Vgcc_ntoaarch64le` (Raspberry Pi 5). Source `qnxsdp-env.sh` first.
- Link sockets explicitly: `-lsocket`. Math: `-lm`. No `-lrt`/`-lpthread` needed (in libc).
- `epoll` -> not available; use `poll`/`select`, or `ionotify()` / pulses for event-driven code.
- `inotify` -> available, but in `libfsnotify` (link `-lfsnotify`) and needs the `fsevmgr` service running; otherwise `ionotify()` or polling.
- Adaptive Partitioning (APS) was removed in QNX 8.0 -> priorities, `SCHED_SPORADIC`, runmasks.
- `<execinfo.h>` -> `<backtrace.h>` (`-lbacktrace`).
- Mutexes use priority inheritance by default; `PTHREAD_PRIO_NONE` or semaphores used as locks can cause priority inversion (check with `diagnose_sync`).
- `/proc/<pid>/stat` text files -> QNX `/proc` exposes binary `devctl` interfaces; use `pidin` or `devctl(DCMD_PROC_*)`.
- `sched_setaffinity` -> `ThreadCtl(_NTO_TCTL_RUNMASK, ...)`.
- `clock_nanosleep`, `timer_create`, POSIX mqueues: supported.
- Real-time priorities: `pthread_setschedparam` with SCHED_FIFO/SCHED_RR; priorities 1..255.
- IPC: prefer native message passing (`ChannelCreate`/`MsgSend`/`MsgReceive`/`MsgReply`) for deterministic latency.
- Drivers live in user space as resource managers (`resmgr_attach`) — a crash does not take the kernel down.
- Logging: `slog2` (`slog2_register`, `slog2f`), read with `slog2info`.
- Build systems: CMake with the QNX toolchain file, or `make` with `CC=qcc`.
