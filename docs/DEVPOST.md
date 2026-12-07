# Devpost submission text

**Project name:** qnx-mcp: let an AI agent drive QNX 8.0
**Category:** Developer Tooling & Host Tools
**Tagline:** An MCP server that lets Claude and other AI agents build, deploy, run and debug software on QNX 8.0, and teaches them QNX.

## Inspiration
AI coding agents have changed how we write software on Linux, but on QNX they are blind. They can't run `qcc`, can't reach the target, and they write Linux code (`epoll`, `inotify`, `/proc/loadavg`) that doesn't build. Worse, they don't know QNX's own failure modes, such as message-passing deadlocks. We wanted an agent that works on QNX like a QNX engineer.

## What it does
qnx-mcp is a Model Context Protocol server. Once connected, the agent can:
- **port_check**: scan a codebase for Linux-only APIs and get the QNX 8.0 replacement for each.
- **build / build_deploy_run**: cross-compile with `qcc` from SDP 8.0, copy to the target, run, and read the result.
- **diagnose_blocking**: snapshot the thread table with `pidin`, build a wait-for graph of SEND/REPLY-blocked threads and report deadlock cycles, plus threads stuck on mutexes, condvars and semaphores.
- Observe the target: `target_info`, `processes`, `thread_states`, `system_logs` (slog2info), `cpu_hogs`, `resource_managers`, file read/write.
- Read a Linux→QNX porting cheat-sheet as an MCP resource.

In the demo, Claude ports a Linux system monitor to QNX 8.0 running in QEMU, fixing its own compiler errors, then finds and fixes a two-process MsgSend deadlock.

## Impact: who needs this and why QNX
QNX runs the software that must not fail: digital cockpits and ADAS in cars, medical devices, industrial robots and controllers. Two trends collide there:
- **More Linux code is moving onto QNX.** Software-defined-vehicle and robotics teams bring Linux middleware and sensor stacks to QNX for determinism and safety certification. Every `epoll`, `inotify` or `/proc` text read has to be found and rewritten.
- **AI coding agents are trained mostly on Linux.** Out of the box they write code that does not build on QNX, and they cannot see a QNX target at all, so they cannot check their own work.

QNX engineers are scarce, so this porting and debugging work is slow and expensive. qnx-mcp gives the agent what a QNX engineer has: the toolchain, the target, and QNX-specific knowledge. It points out Linux-only calls with their QNX replacement, builds with `qcc`, runs on the target, and reads the system state.

Why QNX is the right foundation, and why the tool must understand it: microkernel message passing is what gives QNX its fault isolation and predictable timing. The same synchronous MsgSend/MsgReceive model also creates failure modes that Linux developers and Linux-trained agents have never seen, such as SEND/REPLY deadlocks. `diagnose_blocking` lets the agent detect and explain them from live `pidin` state. For targets that may be safety-critical devices, the server refuses destructive commands by default and installs nothing on the target.

## How we built it
Python and the official MCP SDK, 15 tools plus one resource. Host-side builds call `qcc` after sourcing `qnxsdp-env.sh`; target access is plain SSH/SCP, so nothing has to be installed on QNX. The deadlock detector parses `pidin` and searches the wait-for graph for cycles, counting a process as blocked only when all of its threads are SEND/REPLY-blocked. A mock target lets anyone, including CI, run every tool without QNX.

## Challenges we ran into
- **Getting QNX 8.0 running in QEMU on a Windows 10 laptop.** KVM is not available inside WSL2 on Windows 10, so `mkqnximage --run` failed. We boot the image with plain QEMU (TCG) and user-mode networking with an SSH port-forward (`scripts/run-qemu.sh`).
- **sshd crashed at boot** with a memory fault under QEMU's emulated `-cpu max`: OpenSSL's CPU feature detection picked instructions the emulator mishandles. Starting sshd with `OPENSSL_ia32cap=0:0` fixed it.
- **A truncated SDK install.** Three files of the first SDP 8.0 install were cut at exactly 20 MiB, so `qcc` segfaulted although the installer's verification passed. A clean reinstall fixed it.
- **Real `pidin` output is noisy.** io-sock alone has 20+ worker threads parked on SEM/CONDVAR. The first real run flooded the report, so `diagnose_blocking` now groups sync waits per process and only flags MUTEX, WAITPAGE and STOPPED.
- **QNX has no `uptime` command**, which a Linux-trained tool assumed. Every command the server runs is now checked against a real QNX 8.0 target (`scripts/smoke_real.py`).

## Accomplishments that we're proud of
- An agent that diagnoses a microkernel-specific bug from live system state.
- Zero footprint on the target, and a guard that refuses commands that could brick it.
- A complete tutorial, from an empty machine to an agent porting code on QNX.

## What we learned
- How much an agent needs the *platform's* knowledge, not just a shell: with `port_check` and the porting notes, Claude wrote an idiomatic QNX event loop (`timer_create` + `SIGEV_PULSE` + `MsgReceivePulse`) on the first try and only needed one compiler fix.
- QNX message passing makes a whole class of bugs visible in one place: the `Blocked` column of `pidin` is effectively a wait-for graph, so deadlock detection is a few lines of graph search.
- Keeping the target untouched (stock SSH and utilities only) makes the tool work on any QNX 8.0 image, from QEMU to a Raspberry Pi 5.

## What's next
Support for the QNX Toolkit in VS Code, gdb/pdebug remote debugging tools, tracelogger analysis, and Raspberry Pi 5 hardware I/O tools.

## Built with
qnx, qnx-sdp-8.0, qemu, python, model-context-protocol, claude

## Links
- Repo: https://github.com/tannguyen-it/qnx-mcp (Apache-2.0)
- Video: https://youtu.be/d79ru4a7Cso
- Tutorial (Best Codelab/Tutorial bonus): https://github.com/tannguyen-it/qnx-mcp/blob/main/docs/TUTORIAL.md
