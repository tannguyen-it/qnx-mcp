"""qnx-mcp: Model Context Protocol server for QNX 8.0 targets.

Gives an AI agent a safe, structured toolbox for the inner dev loop on QNX:
build on host with qcc -> deploy -> run -> observe (pidin, slog2info, hogs, sysinfo).
"""
from __future__ import annotations

import os
import shlex
import tempfile

from mcp.server.fastmcp import FastMCP

from . import analysis
from .target import make_target

mcp = FastMCP("qnx")
T = make_target()

# Commands that could brick the target are refused unless QNX_MCP_ALLOW_DANGEROUS=1.
_DENY = ("shutdown", "mkqnx6fs", "dinit", "fdisk", "rm -rf /", "slay -9 procnto")


def _guard(cmd: str) -> str | None:
    if os.environ.get("QNX_MCP_ALLOW_DANGEROUS") == "1":
        return None
    for bad in _DENY:
        if bad in cmd:
            return f"refused: '{bad}' is blocked (set QNX_MCP_ALLOW_DANGEROUS=1 to allow)"
    return None


@mcp.tool()
def target_info() -> str:
    """Identify the QNX target: OS version, CPU, memory, uptime."""
    return T.run("uname -a; echo; pidin info").text()


@mcp.tool()
def run(command: str, timeout_s: int = 60) -> str:
    """Run a shell command on the QNX target and return exit code + output."""
    if (msg := _guard(command)):
        return msg
    return T.run(command, timeout=timeout_s).text()


@mcp.tool()
def processes(filter: str = "") -> str:
    """List processes and threads (pidin) with state and priority. Optional name filter."""
    cmd = "pidin -f anbhJ"
    if filter:
        cmd += f" | grep -i {shlex.quote(filter)}"
    return T.run(cmd).text()


@mcp.tool()
def thread_states(pid: int) -> str:
    """Detailed thread states, priorities and blocking reasons for one process (pidin -p)."""
    return T.run(f"pidin -p {int(pid)} -f tbhJNpm").text()


@mcp.tool()
def system_logs(lines: int = 100, buffer: str = "") -> str:
    """Read the QNX system log (slog2info). Optional buffer-set name to filter."""
    cmd = "slog2info" + (f" -b {shlex.quote(buffer)}" if buffer else "")
    return T.run(f"{cmd} | tail -n {int(lines)}").text()


@mcp.tool()
def cpu_hogs(iterations: int = 2) -> str:
    """Show which processes/threads consume CPU (hogs)."""
    return T.run(f"hogs -i {int(iterations)} -s 1", timeout=30).text()


@mcp.tool()
def resource_managers() -> str:
    """List registered path names (resource managers) under /dev and /proc mount points."""
    return T.run("ls -l /dev; echo; pidin -f an ar | head -n 80").text()


@mcp.tool()
def stop_process(pid: int, signal: str = "TERM") -> str:
    """Send a signal (TERM, INT, KILL, HUP...) to a process on the target, e.g. to clear a hung test.
    Refuses procnto (pid 1) and pid 0."""
    sig = signal.upper().removeprefix("SIG")
    if not sig.isalnum():
        return "refused: invalid signal name"
    if pid <= 1 and os.environ.get("QNX_MCP_ALLOW_DANGEROUS") != "1":
        return "refused: pid 0/1 is the kernel (procnto); stopping it would reboot the target"
    return T.run(f"kill -{sig} {int(pid)}; sleep 1; pidin -p {int(pid)} 2>/dev/null || echo 'pid {int(pid)} is gone'").text()


@mcp.tool()
def write_file(remote_path: str, content: str) -> str:
    """Write a text file on the target (config, script, source)."""
    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        f.write(content)
        tmp = f.name
    try:
        return T.push(tmp, remote_path).text()
    finally:
        os.unlink(tmp)


@mcp.tool()
def read_file(remote_path: str, max_bytes: int = 20000) -> str:
    """Read a text file from the target."""
    return T.run(f"head -c {int(max_bytes)} {shlex.quote(remote_path)}").text()


@mcp.tool()
def build(sources: list[str], output: str, flags: str = "-Wall -O2") -> str:
    """Cross-compile C/C++ sources on the host with QNX SDP 8.0 qcc for the configured arch."""
    return T.host_build(sources, output, flags).text()


@mcp.tool()
def deploy_and_run(local_binary: str, args: str = "", remote_dir: str = "/tmp", timeout_s: int = 60) -> str:
    """Copy a host-built binary to the target, chmod +x, run it, return output."""
    name = os.path.basename(local_binary)
    remote = f"{remote_dir.rstrip('/')}/{name}"
    r = T.push(local_binary, remote)
    if r.code != 0:
        return "deploy failed\n" + r.text()
    return T.run(f"chmod +x {shlex.quote(remote)} && {shlex.quote(remote)} {args}", timeout=timeout_s).text()


@mcp.tool()
def build_deploy_run(sources: list[str], args: str = "", flags: str = "-Wall -O2") -> str:
    """One-shot inner loop: qcc build on host -> deploy -> run on target."""
    out = os.path.join(tempfile.mkdtemp(prefix="qnxmcp-"), "app")
    b = T.host_build(sources, out, flags)
    if b.code != 0:
        return "build failed\n" + b.text()
    return "build ok\n" + deploy_and_run(out, args)


@mcp.tool()
def port_check(paths: list[str]) -> str:
    """Scan host-side C/C++ sources (files or directories) for Linux-only APIs (epoll, inotify, eventfd,
    timerfd, /proc text files, sysfs, sched_setaffinity, linux/* headers...) and return each hit with the
    QNX 8.0 replacement. Run this before porting a Linux app; no target needed."""
    return analysis.format_findings(analysis.port_check(paths))


@mcp.tool()
def diagnose_blocking() -> str:
    """Snapshot all threads with pidin and analyse QNX message-passing: detects SEND/REPLY deadlock cycles
    between processes and lists threads blocked on mutexes, condvars, semaphores or other processes.
    Use this when an app on the target hangs."""
    r = T.run("pidin")
    if r.code != 0:
        return r.text()
    return analysis.blocking_report(r.stdout)


_PROBE_SRC = os.path.join(os.path.dirname(__file__), "probe", "syncprobe.c")
_PROBE_REMOTE = "/tmp/qnxmcp-syncprobe"
_probe_pushed = False   # copy once per server session; later calls only check it is still there


def _ensure_probe(push: bool = True) -> str | None:
    """Cross-compile syncprobe.c with qcc (cached per arch) and copy it to the target. Returns an error or None."""
    cache = os.path.join(os.path.expanduser("~"), ".cache", "qnx-mcp")
    os.makedirs(cache, exist_ok=True)
    binary = os.path.join(cache, f"syncprobe-{T.arch}")
    if not os.path.exists(binary) or os.path.getmtime(binary) < os.path.getmtime(_PROBE_SRC):
        b = T.host_build([_PROBE_SRC], binary, "-Wall -O2")
        if b.code != 0:
            return "could not build the sync probe with qcc\n" + b.text()
    if not push:
        return None
    r = T.push(binary, _PROBE_REMOTE)
    if r.code != 0:
        return "could not copy the sync probe to the target\n" + r.text()
    return None


@mcp.tool()
def diagnose_sync(pids: list[int] | None = None) -> str:
    """Find mutex deadlocks, wait chains and priority inversion on the target, using the kernel's own view
    of every thread (effective vs. base priority, state, what it is blocked on, mutex owner, CPU use).
    qnx-mcp builds a small probe with qcc and copies it to /tmp on first use; nothing is installed.
    Use this when a high-priority thread misses deadlines or an app hangs on a mutex. Optional pids
    limit the scan to those processes (servers they talk to are not followed then)."""
    global _probe_pushed
    if (err := _ensure_probe(push=not _probe_pushed)):
        return err
    _probe_pushed = True
    args = " ".join(str(int(p)) for p in pids or [])
    sep = "=====QNXMCP====="
    cmd = (f"chmod +x {_PROBE_REMOTE} 2>/dev/null; test -x {_PROBE_REMOTE} || exit 99; {_PROBE_REMOTE} {args}; echo {sep}; sleep 1; {_PROBE_REMOTE} {args}; "
           f"echo {sep}; pidin")
    r = T.run(cmd, timeout=60)
    if r.code == 99:                      # first use on this target (or after a reboot): copy the probe
        if (err := _ensure_probe(push=True)):
            return err
        r = T.run(cmd, timeout=60)
    if r.code != 0 or r.stdout.count(sep) < 2:
        return r.text()
    first, second, pidin_out = r.stdout.split(sep, 2)
    names, threads = analysis.merge_snapshots(first, second, 1.0)
    owners = analysis.mutex_owners(analysis.parse_pidin(pidin_out))   # pidin also names mutex owners
    return analysis.sync_report(names, threads, owners)


@mcp.resource("qnx://porting-notes")
def porting_notes() -> str:
    """Cheat-sheet of Linux -> QNX 8.0 API differences agents should know when porting."""
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "porting_notes.md"), encoding="utf-8") as f:
        return f.read()


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
