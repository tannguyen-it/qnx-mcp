# Driving QNX 8.0 with an AI agent

*From an empty machine to Claude porting and debugging a real app on QNX 8.0 in QEMU, in about 45 minutes.*

**What you'll build:** a setup where an AI coding agent can compile code for QNX, deploy it to a QNX 8.0 virtual machine, run it, read the system log and thread table, and fix what it finds, all through [qnx-mcp](../README.md).

**What you'll learn:**

* How to get QNX SDP 8.0 for free and boot QNX 8.0 in QEMU.
* What the Model Context Protocol (MCP) is and how to give an agent new tools.
* The main differences between Linux and QNX an agent must know when porting.
* How QNX message passing works, and how to recognise a SEND/REPLY deadlock in `pidin`.

**You need:** a Linux PC (or Windows with WSL2) with 8 GB RAM and virtualization enabled, Python 3.10+, and an MCP client. We use [Claude Code](https://claude.com/claude-code); any MCP client works.

---

## 1. Try the tools without QNX (5 min)

Before installing anything heavy, see what the agent will get.

```bash
git clone https://github.com/tannguyen-it/qnx-mcp && cd qnx-mcp
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
claude mcp add qnx-mock -e QNX_MCP_MOCK=1 -- qnx-mcp
claude
```

Ask: *"Use the qnx-mock tools. Is anything on the target hung?"*

The agent calls `diagnose_blocking`. The mock target contains a deliberate deadlock, so you'll see:

```
DEADLOCK: message-passing cycle /tmp/sensor_srv(28683) -> /tmp/logger_srv(28684) -> /tmp/sensor_srv(28683).
```

Now ask: *"Check examples/linux-sysmon for anything that won't build on QNX."* The agent calls `port_check` and lists every Linux-only call with its QNX replacement. That part runs entirely on your host.

## 2. Get QNX SDP 8.0 and boot QNX in QEMU (20 min)

1. Create a myQNX account and request the free non-commercial license at [QNX Everywhere](https://qnx.software/en/developers/get-started/qnx-everywhere).
2. Install the **QNX Software Center**, sign in, and install **QNX SDP 8.0** (default location `~/qnx800`).
3. Load the environment in every shell where you build:

   ```bash
   source ~/qnx800/qnxsdp-env.sh
   qcc -V                     # lists gcc_ntox86_64, gcc_ntoaarch64le, ...
   ```

4. **QEMU needs two extra SDP packages.** In QNX Software Center → *Install New Packages*, add **Connectivity - PCI HW Module x86** and **Networking - io-sock Virtio Drivers**, otherwise `mkqnximage --type=qemu` refuses to build.

5. Install QEMU and create a QNX 8.0 x86_64 VM image with the `mkqnximage` tool from the SDP, with SSH enabled and your public key baked in:

   ```bash
   sudo apt install qemu-system-x86 bridge-utils
   mkdir -p ~/qnxvm && cd ~/qnxvm
   mkqnximage --type=qemu --arch=x86_64 --ssh-ident=$HOME/.ssh/id_ed25519.pub --run
   ```

   `mkqnximage --help` lists all options. Note the VM's IP address printed at boot (or run `ifconfig` in the QNX shell).

5. Check that you can reach it: `ssh root@<vm-ip> uname -a` should print `QNX ... 8.0.0`.

> **Raspberry Pi 5 instead?** Flash the QNX 8.0 image from QNX Everywhere, use the Pi's IP, port 22, and `QNX_ARCH=gcc_ntoaarch64le`.

## 3. Connect the agent to QNX (5 min)

```bash
export QNX_TARGET_HOST=<vm-ip> QNX_TARGET_PORT=22 QNX_TARGET_USER=root
export QNX_SDP_ENV=~/qnx800/qnxsdp-env.sh QNX_ARCH=gcc_ntox86_64
claude mcp add qnx \
  -e QNX_TARGET_HOST -e QNX_TARGET_PORT -e QNX_TARGET_USER -e QNX_SDP_ENV -e QNX_ARCH \
  -- qnx-mcp
```

Start `claude` and ask *"What QNX target am I connected to?"*. The agent calls `target_info` and answers with the QNX version, CPU and free memory.

**What just happened?** MCP is a small JSON-RPC protocol: the client asks the server which tools it has (name, description, JSON schema), and the model decides when to call them. `qnx-mcp` maps each tool to a host command (`qcc`) or an SSH command on the target (`pidin`, `slog2info`, `hogs`). Nothing is installed on QNX.

## 4. Port a Linux app to QNX (10 min)

`examples/linux-sysmon/sysmon.c` is a small monitor written "the Linux way":

| Linux API it uses | Why it fails on QNX | QNX 8.0 way |
|---|---|---|
| `epoll_*` | not provided | `poll()` / `select()`, or `ionotify()` + pulses |
| `timerfd_*` | not provided | `timer_create()` with `SIGEV_PULSE`, or a `poll()` timeout |
| `inotify_*` | not provided | `ionotify()`, or compare `stat()` mtime |
| `sysinfo()` | not provided | `sysconf()`, `/proc/vm/stats`, `clock_gettime(CLOCK_MONOTONIC)` |
| `/proc/loadavg` | QNX `/proc` is binary (devctl) | CPU usage from `hogs`, or `devctl(DCMD_PROC_INFO)` |
| `-lrt` | in libc already | drop it |

Ask the agent:

> Port examples/linux-sysmon to QNX 8.0 in a new folder examples/qnx-sysmon. Keep the behaviour. Build it, run it on the target with 5 ticks, and show me the output.

Watch the loop: `port_check` → edit → `build_deploy_run` → read `qcc` errors → fix → run again. When it succeeds the output comes from QNX itself.

Tip: the agent can read `qnx://porting-notes`, a short cheat-sheet that ships with the server. Mention it in your prompt if the agent guesses Linux APIs.

## 5. Debug a hang the QNX way (5 min)

QNX is a microkernel: drivers, file systems and services are ordinary processes that talk by **synchronous message passing**. A client calls `MsgSend()` and is **SEND-blocked** until the server calls `MsgReceive()`, then **REPLY-blocked** until it calls `MsgReply()`. If two processes `MsgSend()` to each other before either receives, both wait forever, and `pidin` shows each one blocked on the other's pid.

Build and start the example on the target (ask the agent, or do it yourself):

> Build examples/ipc-deadlock, deploy it, start `deadlock alpha beta &` and `deadlock beta alpha &` in the background. Then tell me why they hang.

The agent calls `diagnose_blocking`:

```
DEADLOCK: message-passing cycle /tmp/deadlock(...) -> /tmp/deadlock(...) -> ...
```

and proposes the fix used by most QNX servers: a dedicated thread that loops on `MsgReceive()`, so the main thread may block in `MsgSend()` without starving its own clients. Run the example with `fixed` as third argument to see it work.

## 6. Make it safe

Agents make mistakes. `qnx-mcp` refuses commands that could destroy the target (`shutdown`, `mkqnx6fs`, `dinit`, `fdisk`, `rm -rf /`, killing `procnto`) unless you set `QNX_MCP_ALLOW_DANGEROUS=1`, and every output is truncated so a runaway log can't flood the model. Keep the target a VM while you experiment.

## Where to go next

* Add your own tool: every tool is a 5-line Python function in `src/qnx_mcp/server.py`.
* Run the same flow on a Raspberry Pi 5 with real sensors.
* QNX codelabs: <https://qnx.github.io/codelabs> · Sample projects: <https://gitlab.com/qnx/projects>
