# qnx-mcp

**Let an AI agent drive QNX 8.0.** `qnx-mcp` is a [Model Context Protocol](https://modelcontextprotocol.io) server that gives agents such as Claude Code a safe, structured toolbox for the QNX inner dev loop: cross-compile with `qcc` on the host, deploy to a QNX 8.0 target (tested on QEMU x86_64), run, and observe with `pidin`, `slog2info` and `hogs`.

It also teaches the agent QNX itself. `port_check` finds Linux-only APIs in a codebase and names the QNX replacement, and `diagnose_blocking` and `diagnose_sync` read live kernel thread state and detect message-passing deadlocks, priority inversion and mutex deadlocks, the QNX bugs that a generic agent has no way to spot.

> Built for the QNX Global Hackathon 2026, category **Developer Tooling & Host Tools**.

## Demo

**Video (2:44):** https://youtu.be/JBFFEh74d2k — every scene recorded on a real QNX 8.0 x86_64 VM in QEMU, rendered from the agent's own logs (`scripts/record_demo.sh`, logs in `docs/demo/`).

### In one paragraph

You point Claude Code at a Linux system monitor that uses `epoll`, `timerfd`, `inotify` and `/proc/loadavg`, and say "port this to QNX and run it on the target". The agent calls `port_check`, rewrites the event loop to `poll()`/`ionotify()`, calls `build_deploy_run`, reads the compiler errors, fixes them, and shows the program running on QNX 8.0 in QEMU. Then two processes hang; the agent calls `diagnose_blocking`, finds the SEND/REPLY cycle, and fixes it with a receive thread. Finally a priority-8 thread starves on a mutex held by a priority-3 thread; `diagnose_sync` names the inversion, the starving thread and the fix, and with priority inheritance the wait drops from 30.1 s to 10.1 s.

## Why it matters
QNX runs the software that must not fail: digital cockpits and ADAS in cars, medical devices, industrial robots and controllers. Two trends collide there:
- **More Linux code is moving onto QNX.** Software-defined-vehicle and robotics teams bring Linux middleware and sensor stacks to QNX for determinism and safety certification. Every `epoll`, `inotify` or `/proc` text read has to be found and rewritten.
- **AI coding agents are trained mostly on Linux.** Out of the box they write code that does not build on QNX, and they cannot see a QNX target at all, so they cannot check their own work.

QNX engineers are scarce, so this porting and debugging work is slow and expensive. qnx-mcp gives the agent what a QNX engineer has: the toolchain, the target, and QNX-specific knowledge. It points out Linux-only calls with their QNX replacement, builds with `qcc`, runs on the target, and reads the system state.

Why QNX is the right foundation, and why the tool must understand it: microkernel message passing is what gives QNX its fault isolation and predictable timing. The same synchronous MsgSend/MsgReceive model also creates failure modes that Linux developers and Linux-trained agents have never seen, such as SEND/REPLY deadlocks, and real-time bugs such as priority inversion. `diagnose_blocking` and `diagnose_sync` let the agent detect and explain them from live kernel state. For targets that may be safety-critical devices, the server refuses destructive commands by default and installs nothing permanent: the only file it adds is a small probe in `/tmp`.

## Tools

| Tool | What it does |
|---|---|
| `port_check` | Static scan of host sources for Linux-only APIs (epoll, inotify, eventfd, timerfd, signalfd, sysinfo, prctl, CPU affinity, `linux/*` headers, `/proc` text files, sysfs, `-lrt`...) with the QNX 8.0 replacement for each hit. No target needed. |
| `diagnose_blocking` | Runs `pidin`, builds a wait-for graph from SEND/REPLY-blocked threads and reports deadlock cycles, plus threads stuck on mutexes, condvars and semaphores. |
| `diagnose_sync` | Kernel-level view of every thread (effective vs. base priority, state, blocked-on, mutex owner, CPU use) from a small probe that qnx-mcp builds with `qcc` and copies to `/tmp`. Follows wait chains across mutexes, joins and message passing and reports **priority inversion**, mutex deadlocks and priority inheritance at work. |
| `build` | Cross-compile C/C++ on the host with `qcc` from QNX SDP 8.0. |
| `deploy_and_run` / `build_deploy_run` | One-shot build → `scp` → `chmod +x` → run, returning exit code and output. |
| `target_info` | OS version, CPU, memory (`uname`, `pidin info`). |
| `run` | Shell command on the target. Commands that could brick it (`shutdown`, `mkqnx6fs`, `dinit`, `fdisk`...) are refused unless `QNX_MCP_ALLOW_DANGEROUS=1`. |
| `processes` / `thread_states` | `pidin` process and thread state, priority, blocking reason. |
| `system_logs` | `slog2info` system log. |
| `cpu_hogs` | `hogs` CPU usage. |
| `resource_managers` | Path names registered by resource managers. |
| `stop_process` | Signal a process (refuses procnto). |
| `read_file` / `write_file` | Text file I/O on the target. |
| resource `qnx://porting-notes` | Linux → QNX 8.0 cheat-sheet the agent can read. |

## How it compares

Many MCP servers for QNX appeared during the hackathon. Most give the agent the same raw access: build, copy, run, `pidin`, logs, and some add a debugger or crash backtraces. qnx-mcp adds the step after the raw data: it **diagnoses** the bugs that only exist on a microkernel RTOS and tells the agent the fix.

| | typical QNX MCP server | qnx-mcp |
|---|---|---|
| Build, deploy, run, `pidin`, `slog2info` | yes | yes |
| Thread table | raw or parsed `pidin` | plus a kernel-level probe (`DCMD_PROC_TIDSTATUS`): base vs. inherited priority, mutex owner, CPU per thread |
| Message-passing deadlock (SEND/REPLY cycle) | agent must spot it in `pidin` | detected and explained (`diagnose_blocking`) |
| Priority inversion | agent must infer it from traces or timing | detected from live state: waiter, starved holder, the thread that runs instead, and the fix (`diagnose_sync`) |
| Mutex deadlock, wait chains | no | cycle and chain reported with owners |
| Linux-to-QNX porting hints | varies | `port_check` + `qnx://porting-notes` |

## Requirements

| | Tested with |
|---|---|
| QNX OS | **QNX SDP 8.0** (free non-commercial license through [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere)) |
| Target | QNX 8.0 x86_64 image in **QEMU** (`gcc_ntox86_64`), Raspberry Pi 5 (`gcc_ntoaarch64le`) should work but is not tested yet |
| Toolchain | `qcc` from SDP 8.0, sourced via `qnxsdp-env.sh` |
| Host | Linux or Windows (WSL2) with Python 3.10+, OpenSSH client |
| Agent | Any MCP client: Claude Code, Claude Desktop, VS Code... |

## Build and install

```bash
git clone https://github.com/tannguyen-it/qnx-mcp && cd qnx-mcp
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest                      # 16 tests, no QNX needed
```

### Try it without QNX

`QNX_MCP_MOCK=1` swaps the SSH target for a canned one (sample outputs, including a deliberate deadlock), so you can see every tool work before installing the SDK:

```bash
claude mcp add qnx-mock -e QNX_MCP_MOCK=1 -- qnx-mcp
```

### Connect a real QNX 8.0 target in QEMU

1. Install QNX SDP 8.0 with the QNX Software Center and build a QEMU x86_64 image (see `docs/TUTORIAL.md`, step 2). Forward guest port 22 to host port 2222.
2. Copy your SSH public key to the target: `ssh-copy-id -p 2222 root@127.0.0.1`.
3. Configure and register the server:

```bash
export QNX_TARGET_HOST=127.0.0.1 QNX_TARGET_PORT=2222 QNX_TARGET_USER=root
export QNX_SDP_ENV=~/qnx800/qnxsdp-env.sh QNX_ARCH=gcc_ntox86_64
claude mcp add qnx \
  -e QNX_TARGET_HOST -e QNX_TARGET_PORT -e QNX_TARGET_USER -e QNX_SDP_ENV -e QNX_ARCH \
  -- qnx-mcp
```

| Variable | Default | Meaning |
|---|---|---|
| `QNX_TARGET_HOST` | `127.0.0.1` | Target address |
| `QNX_TARGET_PORT` | `2222` | SSH port (QEMU port-forward) |
| `QNX_TARGET_USER` | `root` | SSH user |
| `QNX_TARGET_KEY` | — | Private key path (optional) |
| `QNX_SDP_ENV` | — | Path to `qnxsdp-env.sh`, sourced before `qcc` |
| `QNX_ARCH` | `gcc_ntox86_64` | `qcc -V` variant; `gcc_ntoaarch64le` for Raspberry Pi 5 |
| `QNX_MCP_MOCK` | — | `1` = canned target, no QNX needed |
| `QNX_MCP_ALLOW_DANGEROUS` | — | `1` = allow blocked commands |

## Examples

* `examples/linux-sysmon/` — Linux-only monitor (epoll, timerfd, inotify, sysinfo, `/proc/loadavg`). Input for the porting demo.
* `examples/ipc-deadlock/` — two QNX processes that deadlock on `MsgSend`; run with `fixed` for the corrected version.

## How it works

```
 Claude / any MCP client
        │  MCP (stdio)
        ▼
   qnx-mcp server ──── port_check, porting notes (pure Python, host only)
        │
        ├── host: bash -lc "source qnxsdp-env.sh && qcc -V<arch> ..."
        └── target: ssh / scp ──► QNX 8.0 (QEMU or RPi 5)
                                   pidin · slog2info · hogs · your binary
```

No agent or daemon runs on the target; it only needs the stock SSH server and utilities.

## Tutorial

[`docs/TUTORIAL.md`](docs/TUTORIAL.md) (Windows users: [`docs/WINDOWS_WSL2.md`](docs/WINDOWS_WSL2.md)): *Driving QNX 8.0 with an AI agent* — from an empty machine to an agent porting and debugging a real app on QNX in QEMU.

## License

[Apache-2.0](LICENSE)
