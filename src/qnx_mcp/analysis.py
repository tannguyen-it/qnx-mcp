"""Pure-Python analysis helpers. No QNX SDK or target needed, so they are fully unit-testable.

* port_check     - static scan of C/C++ sources for Linux-only APIs, with the QNX 8.0 replacement.
* parse_pidin    - parse default `pidin` output into thread records.
* find_deadlocks - build a wait-for graph from SEND/REPLY-blocked threads and report cycles.
* sync_report    - from the syncprobe snapshot (kernel thread status), find mutex deadlocks, wait chains,
                   priority inversion and priority inheritance.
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
     "inotify exists on QNX 8.0 but is not in libc: link -lfsnotify and make sure fsevmgr runs on the target. "
     "Without fsevmgr use ionotify() on the file descriptor, or poll the file's mtime."),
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
    (r"#\s*include\s*<execinfo\.h>|\bbacktrace_symbols(_fd)?\s*\(", "execinfo backtrace",
     "No <execinfo.h>. QNX has <backtrace.h> (bt_get_backtrace, bt_sprn_memmap; link -lbacktrace), or read core files with ntox86_64-gdb."),
    (r"#\s*include\s*<sys/aps\.h>|\bSCHED_APS_|\baps_", "Adaptive Partitioning (APS)",
     "APS was removed in QNX 8.0. Budget CPU with priorities, SCHED_SPORADIC and runmasks (ThreadCtl _NTO_TCTL_RUNMASK)."),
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


_PIDIN_ROW = re.compile(r"^\s*(\d+)\s+(\d+)\s+(.+?)\s+(\d+[a-z])\s+([A-Z][A-Z_]*)\s*(.*?)\s*$")
# MUTEX rows look like "(0x27d2dec030) 704532-02 #0": object address, owner pid-tid, sync id.
_OWNER = re.compile(r"(\d+)-(\d+)")


def parse_pidin(text: str) -> list[Thread]:
    """Parse default `pidin` output (columns: pid tid name prio STATE Blocked).

    Continuation rows (pid omitted for extra threads) inherit the previous pid and name.
    """
    threads: list[Thread] = []
    last_pid, last_name = None, ""
    cont = re.compile(r"^\s+(\d+)\s+(\d+[a-z])\s+([A-Z][A-Z_]*)\s*(.*?)\s*$")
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


def mutex_owners(threads: list[Thread]) -> dict[tuple[int, int], tuple[int, int]]:
    """(pid, tid) of each MUTEX-blocked thread -> (pid, tid) of the owner, from pidin's Blocked column."""
    out = {}
    for t in threads:
        if t.state == "MUTEX" and (m := _OWNER.search(t.blocked)):
            out[(t.pid, t.tid)] = (int(m.group(1)), int(m.group(2)))
    return out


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
        for (wp, wt), (op, ot) in mutex_owners(threads).items():
            lines.append(f"  {names.get(wp, '?')}({wp}) tid {wt} waits on a mutex held by {names.get(op, '?')}({op}) tid {ot}"
                         " (run diagnose_sync for priorities and wait chains)")
    return "\n".join(lines)


# ---------------------------------------------------------------- sync probe: mutex chains, priority inversion

@dataclass
class PThread:
    """One thread as seen by the kernel (syncprobe output)."""
    pid: int
    tid: int
    prio: int          # effective priority (includes priority inheritance)
    real: int          # base priority the thread asked for
    policy: int
    state: str
    sutime: int        # CPU time in ns
    kind: str          # conn / sync / join / chan / -
    a: str
    b: str
    cpu: float = 0.0   # % of one CPU between two snapshots, if we have two

    @property
    def key(self) -> tuple[int, int]:
        return (self.pid, self.tid)

    @property
    def boosted(self) -> bool:
        return self.prio > self.real


def parse_probe(text: str) -> tuple[dict[int, str], list[PThread]]:
    names: dict[int, str] = {}
    threads: list[PThread] = []
    for line in text.splitlines():
        f = line.rstrip("\n").split("\t")
        if f[0] == "P" and len(f) >= 3 and f[1].isdigit():
            names[int(f[1])] = os.path.basename(f[2]) or f[2]
        elif f[0] == "T" and len(f) >= 11:
            try:
                threads.append(PThread(int(f[1]), int(f[2]), int(f[3]), int(f[4]), int(f[5]), f[6],
                                       int(f[7]), f[8], f[9], f[10]))
            except ValueError:
                continue
    return names, threads


def merge_snapshots(first: str, second: str, interval_s: float) -> tuple[dict[int, str], list[PThread]]:
    """Use the second snapshot for state and the CPU time difference for a per-thread CPU %."""
    _, before = parse_probe(first)
    names, after = parse_probe(second)
    prev = {t.key: t.sutime for t in before}
    for t in after:
        if t.key in prev and interval_s > 0:
            t.cpu = min(100.0, max(0.0, (t.sutime - prev[t.key]) / (interval_s * 1e9) * 100))
    return names, after


def decode_owner(word: str, threads: list[PThread], waiter_pid: int) -> tuple[int, int] | None:
    """Map a sync_t __owner word to a thread. The kernel stores ((pid << 16) | tid) with the top bit
    (_NTO_SYNC_WAITING) set while others wait, so the pid is truncated to 15 bits."""
    try:
        v = int(word, 16) if word.startswith("0x") else int(word)
    except ValueError:
        return None
    v &= 0x7FFFFFFF
    if v == 0:
        return None
    tid, pid_low = v & 0xFFFF, (v >> 16) & 0x7FFF
    keys = {t.key for t in threads}
    # Prefer the waiter's own process (private mutexes), then any process whose low pid bits match.
    if (waiter_pid, tid) in keys and (waiter_pid & 0x7FFF) == pid_low:
        return (waiter_pid, tid)
    for pid, t in keys:
        if t == tid and (pid & 0x7FFF) == pid_low:
            return (pid, t)
    if pid_low == 0 and (waiter_pid, tid) in keys:      # some libc builds store only the tid
        return (waiter_pid, tid)
    return None


def sync_report(names: dict[int, str], threads: list[PThread],
                owners: dict[tuple[int, int], tuple[int, int]] | None = None) -> str:
    if not threads:
        return "Could not parse syncprobe output."
    by_key = {t.key: t for t in threads}
    by_pid: dict[int, list[PThread]] = {}
    for t in threads:
        by_pid.setdefault(t.pid, []).append(t)

    def label(t: PThread) -> str:
        nm = names.get(t.pid, "?")
        pr = f"prio {t.prio}" if not t.boosted else f"prio {t.real}->{t.prio} (inherited)"
        cpu = f", {t.cpu:.0f}% CPU" if t.cpu >= 1 else ""
        return f"{nm}({t.pid}) tid {t.tid} [{t.state}, {pr}{cpu}]"

    # Who does each blocked thread wait on? (thread -> thread)
    waits: dict[tuple[int, int], tuple[tuple[int, int], str]] = {}
    for t in threads:
        if t.state == "MUTEX" and t.kind == "sync":
            o = (owners or {}).get(t.key) or decode_owner(t.b, threads, t.pid)
            if o and o != t.key and o in by_key:
                waits[t.key] = (o, f"mutex {t.a}")
        elif t.state == "JOIN" and t.kind == "join" and t.a.isdigit():
            o = (t.pid, int(t.a))
            if o in by_key:
                waits[t.key] = (o, "pthread_join")
        elif t.state in ("SEND", "REPLY") and t.kind == "conn" and t.a.isdigit():
            srv = by_pid.get(int(t.a), [])
            # The server can only help us if one of its threads gets CPU: point at its best runnable
            # thread, or else at a blocked thread so the chain continues.
            runnable = [s for s in srv if s.state in ("READY", "RUNNING")]
            blocked = [s for s in srv if s.state not in ("RECEIVE", "READY", "RUNNING")]
            nxt = max(runnable, key=lambda s: s.prio) if runnable else (blocked[0] if blocked else None)
            if nxt is not None and nxt.pid != t.pid:
                waits[t.key] = (nxt.key, f"{t.state} to {names.get(nxt.pid, '?')}")

    def chain(start: tuple[int, int]) -> tuple[list[tuple[int, int]], bool]:
        path = [start]
        while path[-1] in waits:
            nxt = waits[path[-1]][0]
            if nxt in path:
                return path[path.index(nxt):], True
            path.append(nxt)
        return path, False

    lines = [f"{len(threads)} threads in {len(by_pid)} processes (kernel view via DCMD_PROC_TIDSTATUS)."]
    findings = 0

    # 1. Mutex / mixed deadlocks
    seen_cycles: set[frozenset] = set()
    for k in waits:
        path, cyc = chain(k)
        if cyc and frozenset(path) not in seen_cycles:
            seen_cycles.add(frozenset(path))
            findings += 1
            steps = [f"{label(by_key[p])} waits on ({waits[p][1]})" for p in path]
            lines.append("DEADLOCK: wait cycle\n    " + "\n    ".join(steps) + "\n    ... back to the first thread.")
            if all(by_key[p].state == "MUTEX" for p in path):
                lines.append("  Mutexes are taken in different orders. Fix: always lock them in one global order, "
                             "or use pthread_mutex_trylock()/pthread_mutex_timedlock() and back off.")
    in_cycle = {p for c in seen_cycles for p in c}

    # 2. Priority inversion and inheritance along each chain
    runnable = [t for t in threads if t.state in ("READY", "RUNNING")]
    reported: set[tuple[int, int]] = set()
    for k in sorted(waits, key=lambda x: -by_key[x].prio):
        if k in in_cycle or k in reported:
            continue
        path, _ = chain(k)
        waiter, end = by_key[k], by_key[path[-1]]
        reported.update(path)
        hops = " -> ".join(label(by_key[p]) for p in path)
        if end.state in ("READY", "RUNNING") and end.prio < waiter.prio:
            starvers = [r for r in runnable if end.prio < r.prio < waiter.prio and r.pid != 1]
            findings += 1
            lines.append(f"PRIORITY INVERSION: {label(waiter)} is waiting on {label(end)}, which is READY but has "
                         f"a lower priority, so it does not get the CPU.")
            lines.append(f"  Chain: {hops}")
            if starvers:
                lines.append("  Running instead (higher than the holder, lower than the waiter): "
                             + ", ".join(label(s) for s in starvers[:5]))
            how = waits[k][1]
            if how.startswith("mutex"):
                lines.append("  Fix: this mutex has no priority inheritance (PTHREAD_PRIO_NONE). Use the QNX default "
                             "PTHREAD_PRIO_INHERIT, or PTHREAD_PRIO_PROTECT with a ceiling of the highest user priority.")
            elif how.startswith(("SEND", "REPLY")):
                lines.append("  Fix: the server does not inherit the client's priority. Do not create the channel with "
                             "_NTO_CHF_FIXED_PRIORITY, or run the server at the priority of its most urgent client.")
            else:
                lines.append("  Fix: raise the priority of the thread being waited on, or remove the dependency.")
        elif end.boosted and len(path) > 1:
            lines.append(f"Priority inheritance at work: {label(end)} was raised from {end.real} to {end.prio} "
                         f"because {label(waiter)} waits on it. Chain: {hops}")
        elif len(path) > 2:
            lines.append(f"Wait chain: {hops}")

    # 3. High-priority waiters on objects without an owner (no inheritance possible)
    for t in threads:
        if t.state in ("SEM", "CONDVAR") and t.prio >= 8 and t.pid != 1:
            lower_starved = [r for r in by_pid[t.pid] if r.state == "READY" and r.prio < t.prio and r.cpu < 1]
            mids = [r for r in runnable if r.cpu >= 50 and lower_starved
                    and min(s.prio for s in lower_starved) < r.prio < t.prio]
            if lower_starved and mids:
                findings += 1
                lines.append(f"POSSIBLE PRIORITY INVERSION: {label(t)} waits on a {t.state.lower()} (no owner, so no "
                             f"priority inheritance) while {label(lower_starved[0])} is starved by {label(mids[0])}. "
                             "If the starved thread is the one that posts/signals, switch to a mutex-protected "
                             "handoff or raise its priority.")

    boosted_free = [t for t in threads if t.boosted and t.key not in reported and t.pid != 1]
    for t in boosted_free[:5]:
        lines.append(f"Note: {label(t)} runs above its base priority (priority inheritance from a client or waiter).")

    if not findings:
        lines.insert(1, "No mutex deadlocks or priority inversions right now.")
    return "\n".join(lines)
