"""Pure-Python analysis helpers. No QNX SDK or target needed, so they are fully unit-testable.

* port_check     - static scan of C/C++ sources for Linux-only APIs, with the QNX 8.0 replacement.
* parse_pidin    - parse default `pidin` output into thread records.
* find_deadlocks - build a wait-for graph from SEND/REPLY-blocked threads and report cycles.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

# (regex, what it is, QNX 8.0 replacement)
LINUX_ONLY: list[tuple[str, str, str]] = [
    (r"#\s*include\s*<sys/epoll\.h>|\bepoll_(create1?|ctl|wait|pwait)\b", "epoll",
     "No epoll on QNX. Use poll()/select(), or ionotify() with pulses for event-driven I/O."),
    (r"#\s*include\s*<sys/inotify\.h>|\binotify_(init1?|add_watch|rm_watch)\b", "inotify",
     "No inotify. Use ionotify() on the file descriptor, or poll the file's mtime."),
    (r"#\s*include\s*<sys/eventfd\.h>|\beventfd\s*\(", "eventfd",
     "No eventfd. Use a pipe(), or a QNX pulse (MsgSendPulse) on a channel."),
    (r"#\s*include\s*<sys/timerfd\.h>|\btimerfd_(create|settime|gettime)\b", "timerfd",
     "No timerfd. Use timer_create() with SIGEV_PULSE (deliver to a channel) or SIGEV_SIGNAL."),
    (r"#\s*include\s*<sys/signalfd\.h>|\bsignalfd\s*\(", "signalfd",
     "No signalfd. Use sigwaitinfo() in a dedicated thread, or SIGEV_PULSE."),
    (r"#\s*include\s*<sys/sysinfo\.h>|\bsysinfo\s*\(", "sysinfo()",
     "No sysinfo(). Read memory from /proc/vm/stats or use sysconf(); uptime via ClockTime()/clock_gettime(CLOCK_MONOTONIC)."),
    (r"#\s*include\s*<sys/prctl\.h>|\bprctl\s*\(", "prctl()",
     "No prctl(). Name threads with pthread_setname_np(); other controls via ThreadCtl()/procmgr_ability()."),
    (r"\bsched_setaffinity\b|\bsched_getaffinity\b|\bCPU_SET\b", "CPU affinity",
     "Use ThreadCtl(_NTO_TCTL_RUNMASK_GET_AND_SET_INHERIT, ...) with a runmask."),
    (r"#\s*include\s*<linux/", "linux/* headers",
     "Linux kernel UAPI headers do not exist. Replace with POSIX headers or QNX devctl()/resource-manager APIs."),
    (r"\"/proc/(self|\d+|%d)/(stat|status|maps|cmdline)\"|\"/proc/(loadavg|meminfo|stat|cpuinfo|uptime)\"",
     "Linux /proc text files",
     "QNX /proc is binary: use devctl(DCMD_PROC_INFO / DCMD_PROC_MAPINFO) on /proc/<pid>/ctl, or the pidin utility."),
    (r"\"/sys/(class|devices|bus)/", "sysfs",
     "No /sys. Hardware is exposed by user-space resource managers under /dev; talk to them with devctl()."),
    (r"\bsplice\s*\(|\btee\s*\(|\bsendfile\s*\(", "splice/tee/sendfile",
     "Not available. Use read()/write() loops, or shared memory (shm_open + mmap) for zero-copy."),
    (r"\bmemfd_create\s*\(", "memfd_create",
     "Use shm_open(SHM_ANON, ...) for anonymous shared memory."),
    (r"\bgettid\s*\(|SYS_gettid", "gettid()",
     "Use gettid() from <process.h> or pthread_self(); thread ids are per-process on QNX."),
    (r"\bsyscall\s*\(", "raw syscall()",
     "Linux syscall numbers mean nothing on QNX. Call the libc function or the QNX kernel call directly."),
    (r"-lrt\b|-lpthread\b|-ldl\b", "Linux link flags",
     "librt/libpthread/libdl are part of libc on QNX; drop them. Sockets need -lsocket."),
]

_COMPILED = [(re.compile(p), what, fix) for p, what, fix in LINUX_ONLY]
SOURCE_EXT = (".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh")
BUILD_FILES = ("Makefile", "makefile", "GNUmakefile", "CMakeLists.txt")


@dataclass
class Finding:
    path: str
    line: int
    api: str
    code: str
    fix: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: [{self.api}] {self.code.strip()}\n    -> {self.fix}"


def _iter_files(paths: list[str]):
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("build", "node_modules")]
                for f in sorted(files):
                    if f.endswith(SOURCE_EXT) or f in BUILD_FILES:
                        yield os.path.join(root, f)
        elif os.path.isfile(p):
            yield p


def port_check(paths: list[str]) -> list[Finding]:
    """Scan sources/build files for Linux-only APIs. Comments are not stripped on purpose (cheap, conservative)."""
    out: list[Finding] = []
    for path in _iter_files(paths):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            for rx, what, fix in _COMPILED:
                if rx.search(line):
                    out.append(Finding(path, i, what, line, fix))
    return out


def format_findings(findings: list[Finding]) -> str:
    if not findings:
        return "No Linux-only APIs found. The code should build with qcc as-is (still check link flags: -lsocket, -lm)."
    apis = sorted({f.api for f in findings})
    head = f"{len(findings)} Linux-only usages ({', '.join(apis)}):\n"
    return head + "\n".join(str(f) for f in findings)


# ---------------------------------------------------------------- pidin / deadlocks

@dataclass
class Thread:
    pid: int
    tid: int
    name: str
    prio: str
    state: str
    blocked: str  # raw "Blocked" column: pid for SEND/REPLY, chid for RECEIVE, etc.


_PIDIN_ROW = re.compile(r"^\s*(\d+)\s+(\d+)\s+(.+?)\s+(\d+[a-z])\s+([A-Z][A-Z_]*)\s*(\S*)\s*$")


def parse_pidin(text: str) -> list[Thread]:
    """Parse default `pidin` output (columns: pid tid name prio STATE Blocked).

    Continuation rows (pid omitted for extra threads) inherit the previous pid and name.
    """
    threads: list[Thread] = []
    last_pid, last_name = None, ""
    cont = re.compile(r"^\s+(\d+)\s+(\d+[a-z])\s+([A-Z][A-Z_]*)\s*(\S*)\s*$")
    for line in text.splitlines():
        m = _PIDIN_ROW.match(line)
        if m:
            pid, tid, name, prio, state, blocked = m.groups()
            last_pid, last_name = int(pid), name.strip()
            threads.append(Thread(int(pid), int(tid), last_name, prio, state, blocked))
            continue
        m = cont.match(line)
        if m and last_pid is not None:
            tid, prio, state, blocked = m.groups()
            threads.append(Thread(last_pid, int(tid), last_name, prio, state, blocked))
    return threads


def find_deadlocks(threads: list[Thread]) -> list[list[int]]:
    """Return cycles of pids in the message-passing wait-for graph.

    A process P waits on Q when *every* thread of P is SEND- or REPLY-blocked and at least one is blocked on Q.
    (A process with a thread still READY/RUNNING/RECEIVE can make progress, so it breaks the cycle.)
    """
    by_pid: dict[int, list[Thread]] = {}
    for t in threads:
        by_pid.setdefault(t.pid, []).append(t)

    edges: dict[int, set[int]] = {}
    for pid, ts in by_pid.items():
        if ts and all(t.state in ("SEND", "REPLY") and t.blocked.isdigit() for t in ts):
            edges[pid] = {int(t.blocked) for t in ts}

    cycles: list[list[int]] = []
    seen: set[frozenset] = set()

    def dfs(start: int, node: int, path: list[int]):
        for nxt in edges.get(node, ()):
            if nxt == start:
                key = frozenset(path)
                if key not in seen:
                    seen.add(key)
                    cycles.append(list(path))
            elif nxt not in path and nxt in edges:
                dfs(start, nxt, path + [nxt])

    for pid in sorted(edges):
        dfs(pid, pid, [pid])
    return cycles


def blocking_report(pidin_text: str) -> str:
    threads = parse_pidin(pidin_text)
    if not threads:
        return "Could not parse pidin output."
    names = {t.pid: t.name for t in threads}
    lines = [f"{len(threads)} threads in {len(names)} processes."]

    cycles = find_deadlocks(threads)
    if cycles:
        for c in cycles:
            chain = " -> ".join(f"{names.get(p, '?')}({p})" for p in c + [c[0]])
            lines.append(f"DEADLOCK: message-passing cycle {chain}. Each process is SEND/REPLY-blocked on the next; "
                         "none will ever MsgReceive/MsgReply. Fix: break the cycle (one side must not MsgSend while "
                         "a client is waiting on it), or use pulses (MsgSendPulse) for the back-channel.")
    else:
        lines.append("No message-passing deadlock cycles.")

    in_cycle = {p for c in cycles for p in c}
    msg = [t for t in threads if t.state in ("SEND", "REPLY") and t.pid not in in_cycle]
    if msg:
        lines.append("Message-blocked threads (normal if brief, e.g. a shell REPLY-blocked on its console driver "
                     "while it waits for input; suspicious if the server is busy or hung):")
        for t in msg[:20]:
            on = f" on {names.get(int(t.blocked), '?')}({t.blocked})" if t.blocked.isdigit() else ""
            if t.blocked.isdigit() and int(t.blocked) in in_cycle:
                on += "  <-- stuck behind the deadlock"
            lines.append(f"  {t.name}({t.pid}) tid={t.tid} prio={t.prio} {t.state}{on}")
        if len(msg) > 20:
            lines.append(f"  ... {len(msg) - 20} more")

    sync = ("MUTEX", "CONDVAR", "SEM", "JOIN", "WAITPAGE", "STOPPED")
    groups: dict[int, dict[str, int]] = {}
    for t in threads:
        if t.state in sync:
            groups.setdefault(t.pid, {}).setdefault(t.state, 0)
            groups[t.pid][t.state] += 1
    if groups:
        lines.append("Threads waiting on sync objects, per process (CONDVAR/SEM is usually an idle worker pool; "
                     "MUTEX, WAITPAGE or STOPPED deserve a closer look):")
        for pid, st in sorted(groups.items(), key=lambda kv: -sum(kv[1].values())):
            counts = ", ".join(f"{n} {s}" for s, n in sorted(st.items()))
            flag = "  <-- check" if {"MUTEX", "WAITPAGE", "STOPPED"} & st.keys() else ""
            lines.append(f"  {names[pid]}({pid}): {counts}{flag}")
    return "\n".join(lines)
