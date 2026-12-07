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

## How we built it
Python and the official MCP SDK. Host-side builds call `qcc` after sourcing `qnxsdp-env.sh`; target access is plain SSH/SCP, so nothing has to be installed on QNX. The deadlock detector parses `pidin` and searches the wait-for graph for cycles, counting a process as blocked only when all of its threads are SEND/REPLY-blocked. A mock target lets anyone, including CI, run every tool without QNX.

## Challenges we ran into
<!-- fill in after testing on the real target, e.g. pidin output differences, QEMU networking -->

## Accomplishments that we're proud of
- An agent that diagnoses a microkernel-specific bug from live system state.
- Zero footprint on the target, and a guard that refuses commands that could brick it.
- A complete tutorial, from an empty machine to an agent porting code on QNX.

## What we learned
<!-- fill in -->

## What's next
Support for the QNX Toolkit in VS Code, gdb/pdebug remote debugging tools, tracelogger analysis, and Raspberry Pi 5 hardware I/O tools.

## Built with
qnx, qnx-sdp-8.0, qemu, python, model-context-protocol, claude

## Links
- Repo: https://github.com/tannguyen-it/qnx-mcp (Apache-2.0)
- Video: <YouTube URL>
- Tutorial (Best Codelab/Tutorial bonus): https://github.com/tannguyen-it/qnx-mcp/blob/main/docs/TUTORIAL.md
